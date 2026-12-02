# TodoBackend – Report Notes

## 1. Environment

| Item   | Version          |
|--------|------------------|
| OS     | Ubuntu 24.04.1 LTS |
| Python | 3.12.3           |
| pip    | 24.0 (system)    |
| git    | 2.43.0           |

All required tools (python3, pip, venv + ensurepip, git, curl, tree) were already installed.

## 2. Project hierarchy

```
.
├── .gitignore               # files git must not track (db.sqlite3, __pycache__, .coverage…)
├── README.md
└── src/                     # all Python code lives here; commands are run from src/
    ├── manage.py            # Django command-line tool (runserver, migrate, test…)
    ├── requirements.txt     # runtime dependencies
    ├── requirements_test.txt# test dependencies (includes requirements.txt with -r)
    ├── todobackend/         # ── the Django PROJECT (global configuration)
    │   ├── settings.py          # base settings (dev, SQLite)
    │   ├── settings_test.py     # settings used when running tests
    │   ├── settings_release.py  # production settings (MySQL, env variables)
    │   ├── urls.py              # ROOT URLconf: /admin/ and '' -> todo.urls
    │   └── wsgi.py              # entry point for a production web server (uwsgi/gunicorn)
    └── todo/                # ── the Django APP (the actual feature)
        ├── models.py            # TodoItem model = the database table
        ├── serializers.py       # converts TodoItem <-> JSON
        ├── views.py             # TodoItemViewSet = the API logic (CRUD + delete all)
        ├── urls.py              # DRF DefaultRouter that generates the /todos URLs
        ├── admin.py             # Django admin registration (empty at the start)
        ├── apps.py              # app configuration (TodoConfig)
        ├── tests.py             # 12 API tests (create, update, patch, delete, delete all)
        └── migrations/
            └── 0001_initial.py  # creates the todo_todoitem table
```

**Project vs app:** the *project* (`todobackend/`) holds configuration shared by everything:
settings, root URLs, WSGI. An *app* (`todo/`) is a self-contained feature (models, views, tests)
that is plugged into the project via `INSTALLED_APPS`. One project can contain many apps.

## 3. Request flow

```
HTTP request  (e.g. POST /todos  {"title": "Walk the dog"})
   │
   ▼
todobackend/urls.py      path('', include('todo.urls'))         # root URLconf
   │
   ▼
todo/urls.py             DefaultRouter: 'todos' -> TodoItemViewSet
   │                     (picks the action: list / create / retrieve / update / partial_update / destroy)
   ▼
todo/views.py            TodoItemViewSet (ModelViewSet)
   │                     perform_create() saves, then stores the item's own URL in `url`
   ▼
todo/serializers.py      TodoItemSerializer: validates JSON -> Python, and Python -> JSON
   │
   ▼
todo/models.py           TodoItem (Django ORM)
   │
   ▼
Database                 SQLite (db.sqlite3) in dev/test, MySQL in release
```

The response follows the same path back: model → serializer (to JSON) → view → HTTP response.

## 4. The three settings files

| File | Used when | Main points |
|------|-----------|-------------|
| `settings.py` | default (`manage.py`, `wsgi.py` set `DJANGO_SETTINGS_MODULE=todobackend.settings`) | DEBUG on, SQLite, installed apps (admin, rest_framework, corsheaders, todo), CORS open to all |
| `settings_test.py` | `--settings=todobackend.settings_test` | imports everything from settings.py, then changes the test runner (originally django-nose + coverage + XML reports) |
| `settings_release.py` | production (Docker/AWS) | imports settings.py, then reads SECRET_KEY, ALLOWED_HOSTS and MySQL credentials from environment variables, sets STATIC_ROOT/MEDIA_ROOT |

`from .settings import *` means "copy all base settings, then override some". This avoids duplication.

## 5. API endpoints

The router is created with `trailing_slash=False`, so URLs are `/todos`, not `/todos/`.

| Method | URL | ViewSet action | Result |
|--------|-----|----------------|--------|
| GET    | `/`            | API root (DefaultRouter) | 200, links to the endpoints |
| GET    | `/todos`       | `list`            | 200, list of all items |
| POST   | `/todos`       | `create`          | 201, new item + `Location` header |
| DELETE | `/todos`       | custom `delete()` | 204, deletes **all** items |
| GET    | `/todos/{id}`  | `retrieve`        | 200, one item |
| PUT    | `/todos/{id}`  | `update`          | 200, full replacement |
| PATCH  | `/todos/{id}`  | `partial_update`  | 200, partial update (e.g. only `completed`) |
| DELETE | `/todos/{id}`  | `destroy`         | 204, deletes one item |
| GET    | `/admin/`      | Django admin      | admin login page |

Item JSON fields: `url` (read-only), `title`, `completed`, `order`.

## 6. Bugs found

### Phase 3 – Original dependencies on Python 3.12

Commands (from `src/`):
```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

**Bug 3.1 – mysql-connector-python==8.0.11 cannot be installed**
```
ERROR: Could not find a version that satisfies the requirement mysql-connector-python==8.0.11
       (from versions: 8.0.5, 8.0.23, ... )
ERROR: No matching distribution found for mysql-connector-python==8.0.11
```
- Cause: 8.0.11 (2018) contains compiled C code and was only published as wheels for old Python
  versions (3.4–3.6). PyPI has no file compatible with Python 3.12, so pip hides it.
- pip resolves all requirements before installing, so **nothing** was installed and the
  other errors were hidden. The remaining packages were then tested one by one.

**Bug 3.2 – uwsgi==2.0.17 fails to build**
```
File ".../uwsgiconfig.py", line 658, in __init__
    self.config.readfp(open_profile(filename))
AttributeError: 'ConfigParser' object has no attribute 'readfp'. Did you mean: 'read'?
ERROR: Failed building wheel for uwsgi
```
- Cause: uwsgi is compiled from source; its build script calls `ConfigParser.readfp()`,
  deprecated since Python 3.2 and **removed in Python 3.12** (replaced by `read_file()`).
- Decision: uwsgi is only a production server; local development uses `runserver`, so it is removed
  from `requirements.txt`.

**Bug 3.3 – Django 2.0 installs but crashes on import**
```
File ".../django/utils/version.py", line 5, in <module>
    from distutils.version import LooseVersion
ModuleNotFoundError: No module named 'distutils'
ImportError: Couldn't import Django. Are you sure it's installed ...
```
- Cause: `distutils` was **removed from the standard library in Python 3.12** (PEP 632).
  Django 2.0 imports it in its very first module, so nothing works (not even `manage.py check`).
- The final `ImportError` message from `manage.py` is misleading: Django *is* installed;
  the real cause is the first traceback. Lesson: "installed" ≠ "works".

**Incident (not a code bug) – network timeout**
```
ReadTimeoutError: HTTPSConnectionPool(host='files.pythonhosted.org', port=443): Read timed out.
```
- Cause: slow connection to PyPI (default pip timeout = 15 s). Fixed with
  `pip install --timeout 120 --retries 5 ...`. Environmental, not a compatibility problem.

### Phase 4 – Code bugs

Each bug was reproduced with a real command **before** fixing it, then the same command was re-run.
Installed after Fix 1: Django 5.2.18, djangorestframework 3.16.1, django-cors-headers 4.9.0.

**Bug 4.2 – `url` removed** (`python manage.py check`)
```
File "src/todo/urls.py", line 2: from django.conf.urls import url, include
ImportError: cannot import name 'url' from 'django.conf.urls'
```
`url()` deprecated in Django 3.1, removed in **Django 4.0** → replaced by `path('', include(router.urls))`.

**Bug 4.3 – `list_route` removed** (`python manage.py check`)
```
File "src/todo/views.py", line 6: from rest_framework.decorators import list_route
ImportError: cannot import name 'list_route' from 'rest_framework.decorators'
```
Deprecated in DRF 3.8, removed in **DRF 3.10** (replaced by `@action`). The import was unused → deleted.

**Bug 4.4 – old assertion name + invalid escape** (`python manage.py test` → 11 OK, 1 error)
```
todo/tests.py:23: SyntaxWarning: invalid escape sequence '\d'
AttributeError: 'TestCreateTodoItem' object has no attribute 'assertRegexpMatches'
```
`assertRegexpMatches` alias removed in **Python 3.12** (use `assertRegex`); invalid escapes in normal
strings became a visible `SyntaxWarning` in **Python 3.12** → use a raw string `r'^http://.+/todos/\d+$'`.

**Bug 4.5 – models.W042** (`python manage.py check`, warning)
```
todo.TodoItem: (models.W042) Auto-created primary key used when not defining a primary key type
```
Since **Django 3.2** the auto primary-key type must be chosen (`DEFAULT_AUTO_FIELD`).
`AutoField` was chosen because migration 0001 already created `id` as AutoField → no table change, IDs kept.

**Bug 4.6 – outdated settings in settings.py** (no error – found by reading + verification)
> Classification: **hardening / deprecation clean-up**, not a crash fix. With no environment
> variables set, the app behaves exactly as before (same SECRET_KEY, DEBUG True, CORS open).
- `USE_L10N`: `grep -rn USE_L10N venv/.../django/` → **0 matches**: removed in **Django 5.0** → dead setting.
- `CORS_ORIGIN_ALLOW_ALL`: still works, because `corsheaders/conf.py` line 42 falls back to it,
  but it was renamed `CORS_ALLOW_ALL_ORIGINS` in **django-cors-headers 3.5** → renamed (modernization, not a crash).
  Verified: `Access-Control-Allow-Origin: *` before and after.
- `SECRET_KEY` hard-coded (security), `DEBUG` hard-coded, `ALLOWED_HOSTS = []` (every request
  rejected with 400 once DEBUG is off) → read from environment variables / explicit hosts.
  Verified: `DEBUG=False python manage.py shell ...` → `settings.DEBUG == False`.

**Bug 4.7 – settings_release.py** (`python manage.py check --settings=todobackend.settings_release`)
```
ImproperlyConfigured: 'mysql.connector.django' isn't an available database backend ...
Database aliases : ['default', 'OPTIONS']      <- OPTIONS seen as a 2nd database
default OPTIONS  : None                        <- strict mode never applied
DEBUG            : True                        <- despite "# Disable debug"
```
After the fix: aliases `['default']`, OPTIONS applied, DEBUG False, and the error becomes the expected
`Error loading MySQLdb module. Did you install mysqlclient?` (driver is in requirements_release.txt,
deliberately not installed locally).

**Bug 4.8 – django-nose** (`python manage.py test --settings=todobackend.settings_test`)
```
ModuleNotFoundError: No module named 'django_nose'
```
Reinstalling is impossible: `nose 1.3.7` itself crashes with `ModuleNotFoundError: No module named 'imp'`
(`imp` removed in **Python 3.12**; nose unmaintained since 2015) → `DiscoverRunner` + `coverage run`.

**Bug 4.9 – migration out of sync** (`python manage.py makemigrations --check --dry-run` → exit 1)
```
todo/migrations/0002_alter_todoitem_completed.py
  ~ Alter field completed on todoitem   (adds blank=True)
```
In Django ≤ 2.0 `BooleanField` forced `blank=True` and left it out of migrations; since **Django 2.1** it
is written explicitly → model and 0001 differ. `sqlmigrate todo 0002` → `(no-op)`: no SQL, bookkeeping only.

**Final verification:** `check` → no issues · `makemigrations --check` → No changes detected ·
`test --settings=todobackend.settings_test` → 12 tests OK.

## 7. Bug table

| # | File | Error message | Cause | Fix |
|---|------|---------------|-------|-----|
| 1a | `requirements.txt` | `No matching distribution found for mysql-connector-python==8.0.11` | No wheel for Python 3.12 (2018 package) | Removed; production driver moved to `requirements_release.txt` (`mysqlclient>=2.2`) |
| 1b | `requirements.txt` | `AttributeError: 'ConfigParser' object has no attribute 'readfp'` (uwsgi build) | `readfp()` removed in Python 3.12 | uwsgi removed (production-only server; `runserver` used locally) |
| 1c | `requirements.txt` | `ModuleNotFoundError: No module named 'distutils'` (Django 2.0) | `distutils` removed in Python 3.12 (PEP 632) | `Django>=5.2,<5.3`, `djangorestframework>=3.16,<3.17`, `django-cors-headers>=4.9,<5`; pytz dropped (Django 4.0+ uses `zoneinfo`) |
| 1d | `requirements_test.txt` | `No module named 'imp'` (nose) | nose/django-nose/pinocchio unmaintained, `imp` removed in Python 3.12 | `-r requirements.txt` + `coverage>=7.6` only |
| 2 | `todo/urls.py` | `ImportError: cannot import name 'url' from 'django.conf.urls'` | `url()` removed in Django 4.0 | `from django.urls import include, path` ; `path('', include(router.urls))` |
| 3 | `todo/views.py` | `ImportError: cannot import name 'list_route' from 'rest_framework.decorators'` | `list_route` removed in DRF 3.10 | Removed the unused import |
| 4 | `todo/tests.py` | `AttributeError: ... no attribute 'assertRegexpMatches'` + `SyntaxWarning: invalid escape sequence '\d'` | Alias removed in Python 3.12; invalid escapes warn in 3.12 | `assertRegex(..., r'^http://.+/todos/\d+$')` |
| 5 | `todo/apps.py`, `settings.py` | `models.W042 Auto-created primary key used when not defining a primary key type` | `DEFAULT_AUTO_FIELD` introduced in Django 3.2 | `default_auto_field` / `DEFAULT_AUTO_FIELD = 'django.db.models.AutoField'` (matches 0001, IDs kept) |
| 6 | `settings.py` | *(no error – silent; hardening / deprecation clean-up)* | `USE_L10N` removed in Django 5.0; `CORS_ORIGIN_ALLOW_ALL` renamed in cors-headers 3.5; hard-coded secret/DEBUG; empty ALLOWED_HOSTS | Removed `USE_L10N`; `CORS_ALLOW_ALL_ORIGINS`; `SECRET_KEY`/`DEBUG` from env vars with old defaults; `ALLOWED_HOSTS = ['localhost','127.0.0.1']` |
| 7 | `settings_release.py` | `ImproperlyConfigured: 'mysql.connector.django' isn't an available database backend` ; aliases `['default','OPTIONS']` ; `DEBUG True` | Oracle backend gone; `OPTIONS` mis-indented (2nd DB); comment/code mismatch | `ENGINE = 'django.db.backends.mysql'`; `OPTIONS` inside `default`; `DEBUG = False` |
| 8 | `settings_test.py` | `ModuleNotFoundError: No module named 'django_nose'` | nose removed (see 1d) | Dropped `django_nose`/`NOSE_ARGS`; `TEST_RUNNER = 'django.test.runner.DiscoverRunner'` |
| 9 | `todo/migrations/` | `makemigrations --check` → `~ Alter field completed on todoitem` (exit 1) | `BooleanField` stopped forcing `blank=True` in Django 2.1 | Generated `0002_alter_todoitem_completed.py` (SQL: no-op) |

## 8. Build & run (Phase 5)

**Scope decision:** the brief is to make the project run by fixing bugs, **without modifying it**.
`models.py`, `serializers.py`, `admin.py` and the view logic are therefore left exactly as in the original.
Proof: `python manage.py makemigrations todo` → `No changes detected in app 'todo'`.

| Command (from `src/`, venv active) | Result |
|---|---|
| `pip install -r requirements_test.txt` | coverage 7.17.2 installed, rest already satisfied |
| `python manage.py makemigrations todo` | No changes detected in app 'todo' |
| `python manage.py migrate` | all migrations OK (admin, auth, contenttypes, sessions, todo 0001 + 0002) → `db.sqlite3` created |
| `python manage.py check` | System check identified no issues |
| `python manage.py test -v 2 --settings=todobackend.settings_test` | Ran 12 tests – OK |
| `coverage run manage.py test --settings=todobackend.settings_test` + `coverage report --include="todo/*"` | 110 statements, 0 missed, **100 %** |

Note: with `-v 2`, one test line (`test_item_has_correct_title ... ok`) can appear glued to the
`Applying todo.0002...` line, because migration messages and test results go to different output streams.

### API test with curl (server: `python manage.py runserver`, http://localhost:8000)

| # | Request | Status | Result |
|---|---------|--------|--------|
| 1 | `POST /todos {"title":"Walk the dog","order":2}` | **201 Created** | `Location: http://localhost:8000/todos/1` |
| 2 | `POST /todos {"title":"Buy milk","order":1}` | **201 Created** | `Location: http://localhost:8000/todos/2` |
| 3 | `GET /todos` | **200 OK** | both items, in **creation (id) order** – no `Meta ordering` in the original model (not modified, by choice) |
| 4 | `PATCH /todos/1 {"completed":true}` | **200 OK** | `completed: true`, title/order kept |
| 5 | `DELETE /todos/2` | **204 No Content** | only item 1 remains |
| 6 | `DELETE /todos` (custom `delete()`) | **204 No Content** | all items deleted |
| 7 | `GET /todos` | **200 OK** | `[]` |
| 8 | `GET /admin/` | **302 Found** → `/admin/login/?next=/admin/` (login page: 200) | admin works |

`.gitignore`: added `venv/` so the virtual environment is never committed.
