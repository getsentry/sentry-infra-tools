reset-python:
	pre-commit clean
	rm -rf .venv
.PHONY: reset-python

.PHONY: tools-test
tools-test:
	pytest -vv .

.PHONY: cli-typecheck
cli-typecheck:
	mypy config_builder --config-file mypy.ini --strict
