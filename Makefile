.PHONY: install demo live run test
install:
	python -m pip install -r requirements-dev.txt
demo:
	python -m ifms.ingest --demo
live:
	python -m ifms.ingest
run:
	python -m uvicorn ifms.app:app --host 127.0.0.1 --port 8000
test:
	python -m pytest -q
