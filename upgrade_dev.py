import os
os.environ['DATABASE_URL'] = 'postgresql://israeli@localhost:5432/afcon360_dev'

from alembic.config import Config
from alembic import command

config = Config('alembic.ini')
command.upgrade(config, 'head')
print('Upgrade complete')