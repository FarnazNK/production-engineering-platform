.PHONY: install test run build
install:
	python -m pip install -r requirements-dev.txt
test:
	python -m pytest -q
run:
	python -m uvicorn factory.api:app --host 127.0.0.1 --port 8080
build:
	docker build -t factory-reference-api .
