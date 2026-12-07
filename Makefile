VENV_NAME?=venv
PYTHON=${VENV_NAME}/bin/python3

.PHONY: requirements run test fmt seed migrate
$(VENV_NAME)/bin/activate:
	test -d $(VENV_NAME) || python3 -m venv $(VENV_NAME)

.env:
	cp env/example.env .env

requirements: $(VENV_NAME)/bin/activate
	$(PYTHON) -m pip install -r requirements.txt -r requirements-test.txt

run: .env
	$(PYTHON) manage.py runserver

test:
	$(PYTHON) -m pytest

fmt:
	$(PYTHON) -m black -l 120 .

seed:
	$(PYTHON) manage.py seed_demo

migrate:
	$(PYTHON) manage.py migrate
