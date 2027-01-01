PY := python

.PHONY: migrate seed test run

migrate:
	$(PY) manage.py migrate --noinput

seed:
	$(PY) scripts/seed.py

test:
	$(PY) manage.py test tests.legacy -v 1

run:
	$(PY) manage.py runserver 127.0.0.1:8000 --noreload
