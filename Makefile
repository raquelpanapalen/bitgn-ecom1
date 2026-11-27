.PHONY: sync run task test inventory

sync:
	uv sync

run:
	uv run ecom1 run

task:
	@if [ -z "$(TASKS)" ]; then echo "usage: make task TASKS='t01 t03'"; exit 1; fi
	uv run ecom1 run $(TASKS)

inventory:
	uv run ecom1 tasks

test:
	uv run pytest -q
