# CI calls `make lint` and `make test`.
PY ?= python3
lint:
	$(PY) -m compileall -q shipops tests
test:
	$(PY) -m pytest -q
