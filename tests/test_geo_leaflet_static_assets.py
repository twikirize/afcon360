"""GEO blueprint must serve the vendored Leaflet files to the Rider WebView."""

def test_geo_blueprint_serves_vendored_leaflet(app, admin_client):
    from tests.test_geo_integration import preserved_module_flags, set_geo

    routes = (
        "/geo/static/vendor/leaflet/1.9.4/leaflet.js",
        "/geo/static/vendor/leaflet/1.9.4/leaflet.css",
        "/geo/static/vendor/leaflet/1.9.4/images/marker-icon.png",
        "/geo/static/vendor/leaflet/1.9.4/images/marker-icon-2x.png",
        "/geo/static/vendor/leaflet/1.9.4/images/marker-shadow.png",
        "/geo/static/vendor/leaflet/1.9.4/images/layers.png",
        "/geo/static/vendor/leaflet/1.9.4/images/layers-2x.png",
    )

    with preserved_module_flags(app):
        set_geo(app, True)
        for route in routes:
            response = admin_client.get(route)
            assert response.status_code == 200, (
                "%s is not served (%s); check GEO blueprint static_folder/url_prefix"
                % (route, response.status_code)
            )
            assert response.data, "%s returned an empty body" % route

        js = admin_client.get(routes[0]).data
        css = admin_client.get(routes[1]).data
        assert len(js) > 10000, "vendored leaflet.js looks truncated"
        assert b".leaflet-container" in css, "vendored leaflet.css looks truncated"
