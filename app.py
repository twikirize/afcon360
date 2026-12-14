import os
import sys
import logging

# Environment information is printed by create_app() after configuration
# resolution, so it reflects what the application actually loaded.

# Setup logging to show errors in console
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.StreamHandler()  # This sends logs to console/shell
    ]
)
logger = logging.getLogger(__name__)

# Only show path debug when troubleshooting (set SHOW_PATH_DEBUG=true)
if os.getenv('SHOW_PATH_DEBUG', 'false').lower() == 'true':
    logger.info("=== Startup Debug Info ===")
    logger.info(f"sys.path: {sys.path}")
    logger.info(f"PYTHONPATH: {os.environ.get('PYTHONPATH', 'not set')}")
    try:
        import app as afcon_app

        logger.info(f"app.__file__: {getattr(afcon_app, '__file__', 'NO FILE')}")
        logger.info(f"has create_app: {hasattr(afcon_app, 'create_app')}")
    except Exception as e:
        logger.error(f"import app failed: {e}")
    logger.info("=== End Debug Info ===")

from app import create_app
from app.config import Config
from app.extensions import socketio

try:
    app = create_app()
    logger.info("Application created successfully")
except Exception as e:
    logger.error(f"Failed to create app: {e}", exc_info=True)
    raise

logger.info("Application ready")

app.config['REQUIRE_EMAIL_VERIFICATION'] = Config.REQUIRE_EMAIL_VERIFICATION


@app.template_filter('strftime')
def strftime_filter(value, fmt):
    if value is None:
        return ''
    return value.strftime(fmt)


@app.context_processor
def inject_config():
    return dict(config=app.config)


if __name__ == "__main__":
    import os

    debug_mode = os.getenv('FLASK_DEBUG', 'true').lower() in ('true', '1', 'yes')
    if debug_mode and os.getenv('FLASK_ENV', 'production') == 'production':
        debug_mode = False
        logger.warning("FLASK_DEBUG=true but FLASK_ENV=production - Disabling debug mode for safety")

    # --- Local-development TLS: FLASK_SSL = none | selfsigned | cert | devca ---
    # See dev_tls.py. Production TLS termination is out of scope (BACKLOG.md).
    from dev_tls import resolve_ssl_mode, detect_lan_ipv4s

    try:
        ssl_mode = resolve_ssl_mode(os.getenv('FLASK_SSL', 'none'))
    except ValueError as exc:
        logger.error(str(exc))
        raise SystemExit(2)
    ssl_enabled = ssl_mode != ''
    ssl_run_kwargs = {}

    if ssl_enabled:
        from dev_tls import build_ssl_context, ensure_devca, ensure_selfsigned

        if ssl_mode == 'selfsigned':
            ssl_cert, ssl_key = ensure_selfsigned()
        elif ssl_mode == 'devca':
            ssl_cert, ssl_key = ensure_devca()
        else:  # ssl_mode == 'cert' — externally supplied pair, never overwritten
            ssl_cert = os.getenv('FLASK_SSL_CERT', '').strip()
            ssl_key = os.getenv('FLASK_SSL_KEY', '').strip()
            if not ssl_cert or not ssl_key:
                logger.error("FLASK_SSL=cert requires FLASK_SSL_CERT and FLASK_SSL_KEY to be set.")
                raise SystemExit(2)
        # Only passed when TLS is on: gevent 26.x crashes on ssl_context=None.
        ssl_run_kwargs['ssl_context'] = build_ssl_context(ssl_cert, ssl_key)

    # With TLS enabled and FLASK_HOST unset, bind all interfaces so a phone on
    # the LAN/hotspot can reach this machine (requirement: reachable, not 127.0.0.1).
    # SECURITY: When debug=True, never bind 0.0.0.0 unless explicitly allowed via
    # ALLOW_LAN_DEBUG=1 — Werkzeug debugger exposes RCE on LAN.
    host = os.getenv('FLASK_HOST', '').strip()
    if not host:
        if ssl_enabled:
            host = '0.0.0.0'
        elif os.getenv('ALLOW_LAN_DEBUG', '').strip().lower() in ('1', 'true', 'yes'):
            host = '0.0.0.0'
        else:
            host = '127.0.0.1'
    port = int(os.getenv('FLASK_PORT', '5000'))

    # Dynamic public base URL for local dev: when PUBLIC_BASE_URL is not
    # explicitly configured, derive it from the current LAN IPv4 + scheme +
    # port so generated links (QR codes, emails) follow the laptop's changing
    # hotspot/LAN IP instead of a stale hard-coded value. This mirrors how
    # certs/devca SANs track the same IPs. Production sets PUBLIC_BASE_URL via
    # .env.prod / reverse proxy, so it is unaffected by this dev-only path.
    _current_public_base = (app.config.get('PUBLIC_BASE_URL') or '').strip()
    _lan_ips = detect_lan_ipv4s()
    from app.utils.url import is_placeholder_public_base
    if is_placeholder_public_base(_current_public_base, _lan_ips):
        _scheme = 'https' if ssl_enabled else 'http'
        if _lan_ips:
            app.config['PUBLIC_BASE_URL'] = f"{_scheme}://{_lan_ips[0]}:{port}"
            logger.info(f"PUBLIC_BASE_URL (dynamic): {app.config['PUBLIC_BASE_URL']}")

    if ssl_enabled and host in ('127.0.0.1', 'localhost', '::1'):
        logger.warning(
            f"FLASK_SSL enabled but FLASK_HOST={host} — a phone on the LAN CANNOT connect. "
            f"Set FLASK_HOST=0.0.0.0 (or unset it)."
        )

    # Server binding. Environment, database and extension information is
    # printed by create_app(); this block reports the reachable listening URLs.
    if ssl_enabled:
        logger.info(f"TLS mode: {ssl_mode}")
        urls = [f"https://localhost:{port}/"]
        urls += [f"https://{ip}:{port}/" for ip in detect_lan_ipv4s()]
        logger.info("Server listening:")
        for url in urls:
            logger.info(f"  {url}")
        if ssl_mode == 'devca':
            logger.info(
                "→ On your phone: install certs/dev-ca-cert.pem as a trusted CA once."
            )
        else:
            logger.info("→ On your phone: accept the self-signed warning.")
    else:
        if host in ('0.0.0.0', '::'):
            urls = [f"http://127.0.0.1:{port}/"]
            urls += [f"http://{ip}:{port}/" for ip in detect_lan_ipv4s()]
        else:
            urls = [f"http://{host}:{port}/"]
        logger.info("Server listening:")
        for url in urls:
            logger.info(f"  {url}")

    try:
        socketio.run(
            app,
            debug=debug_mode,
            use_reloader=False,
            host=host,
            port=port,
            allow_unsafe_werkzeug=True,
            **ssl_run_kwargs
        )
    except Exception as e:
        logger.error(f"Failed to start server: {e}", exc_info=True)
        raise