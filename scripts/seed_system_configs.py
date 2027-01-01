#!/usr/bin/env python
"""
Seed default system configuration values.

Run: python scripts/seed_system_configs.py

The canonical implementation lives in app.auth.post_install_seed so the CLI
and deferred post-install path use the same schema-safe SQL.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app import create_app
from app.auth.post_install_seed import seed_system_configs


def seed_configs() -> None:
    app = create_app()
    with app.app_context():
        count = seed_system_configs(verbose=True)
        print(f"Seeded {count} system configuration value(s)")


if __name__ == "__main__":
    seed_configs()
