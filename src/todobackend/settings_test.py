from .settings import *

# Use Django's built-in test runner (django-nose is incompatible with Python 3.12).
# Coverage is now run separately:
#   coverage run manage.py test --settings=todobackend.settings_test
#   coverage report --include="todo/*"
TEST_RUNNER = 'django.test.runner.DiscoverRunner'
