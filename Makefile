.PHONY: sync run task prod test inventory compare classify

sync:
	uv sync

run:            ## full DEV run of the main agent, 8 trials in parallel
	uv run ecom1 run -j 8

task:           ## make task TASKS='t01 t03'
	@if [ -z "$(TASKS)" ]; then echo "usage: make task TASKS='t01 t03'"; exit 1; fi
	uv run ecom1 run $(TASKS)

prod:           ## full PROD run (look at totals only: PROD is held out)
	uv run ecom1 run -j 8 --prod

compare:        ## make compare RUNS='<run> <run>'
	uv run ecom1 compare $(RUNS)

classify:       ## make classify RUNS='<run> <run>'
	uv run ecom1 classify $(RUNS)

inventory:
	uv run ecom1 tasks

test:
	uv run pytest -q
