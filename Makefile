# Growth Lens. Run `make setup` once, then `make dev` and open http://localhost:3000
SHELL := /bin/bash
PY := .venv/bin/python
PIP := .venv/bin/pip

# DATA=folder runs any of these on a real company's own folder (docs/REAL_DATA.md), never on the demo data.
ifdef DATA
export GL_DATA_DIR := $(DATA)
endif
ifdef GL_DATA_DIR
DEMO_DATA :=
else
DEMO_DATA := data/raw/syndicated_market.csv
endif

.PHONY: dataset datasets backup watch help setup data model dev real demo-only api web test e2e report powerbi weekly weather calibrate frat tune plan bi bi-dev

help:
	@echo "make setup   install Python and Node dependencies (once)"
	@echo "make dev     generate data if needed, build the model, start API :8000 + web :3000"
	@echo "make real DATA=folder  the same app on a real company's data folder (docs/REAL_DATA.md)"
	@echo "make dataset FILE=path NAME=\"its name\"  load any sales or price file, of any size, for the Your datasets page"
	@echo "make test    pytest (metrics, quality rules, NLQ guard, API, report)"
	@echo "make e2e     Playwright end-to-end tests + screenshots into docs/screenshots"
	@echo "make report  build this week's PDF + Excel report into reports/"
	@echo "make weekly  the Monday run: load data/inbox/, rebuild, check, report"
	@echo "make backup  back up what can't be rebuilt into GL_BACKUP_DIR, and test that it restores"
	@echo "make watch   say what is wrong: no Monday report, a load that failed, an old backup"
	@echo "make powerbi export the star schema + DAX measures into exports/powerbi/"
	@echo "make weather fetch real weather history (Open-Meteo, free, no key), then regenerate and rebuild"
	@echo "make tune    choose model settings on held-out weeks, write config/tuned.json (~1 min)"
	@echo "make plan    next year's promo plan (both sides gain) into exports/promo_plan_2027.csv"
	@echo "make bi      build the Evidence dashboards (bi/evidence) from the export: open bi/evidence/build/index.html"
	@echo "make bi-dev  the same, with a live dev server on http://localhost:3000"
	@echo "make calibrate  re-run the M5 calibration (downloads the public M5 data from GitHub, ~50 MB)"
	@echo "make frat FRAT=path  fit multi-week lift and store traffic on dunnhumby Breakfast at the Frat (you download it)"

.venv:
	python3 -m venv .venv
	$(PIP) install -q --upgrade pip

setup: .venv
	$(PIP) install -q -r requirements.txt
	cd web && npm install --no-audit --no-fund
	cd web && npx playwright install chromium

data/raw/syndicated_market.csv:
	$(PY) -m growthlens.generate

data: $(DEMO_DATA)

model: data
	$(PY) -m growthlens.pipeline

dev: model serve

# a new company folder has no model yet: the app starts anyway and says what to load first
real:
	@test -n "$(GL_DATA_DIR)" || (echo "Usage: make real DATA=/path/to/company-folder"; exit 2)
	@$(PY) -m growthlens.company check
	@$(MAKE) serve

# FILE can be several files with the same columns; SET="price=VALUE" corrects a guessed column
dataset:
	@test -n "$(FILE)" -a -n "$(NAME)" || (echo 'Usage: make dataset FILE=path NAME="its name" [SET="price=VALUE"]'; exit 2)
	@$(PY) -m growthlens.anydata add $(FILE) --name "$(NAME)" $(foreach s,$(SET),--set "$(s)") $(foreach o,$(OPTION),--option "$(o)")

# Newer files for a loaded dataset. OVERLAP=replace or OVERLAP=add when some days are already there
dataset-more:
	@test -n "$(FILE)" -a -n "$(TO)" || (echo 'Usage: make dataset-more FILE=path TO="dataset name" [OVERLAP=replace]'; exit 2)
	@$(PY) -m growthlens.anydata more "$(TO)" $(FILE) $(if $(OVERLAP),--overlap $(OVERLAP))

dataset-undo:
	@test -n "$(TO)" || (echo 'Usage: make dataset-undo TO="dataset name"'; exit 2)
	@$(PY) -m growthlens.anydata undo "$(TO)"

datasets:
	@$(PY) -m growthlens.anydata list

.PHONY: serve
serve:
	@echo "API http://localhost:8000/docs   Web http://localhost:3000"
	@trap 'kill 0' EXIT; \
	  .venv/bin/uvicorn api.main:app --port 8000 --timeout-keep-alive 120 --reload --reload-dir api --reload-dir growthlens & \
	  (cd web && npm run dev) & \
	  wait

api: model
	.venv/bin/uvicorn api.main:app --port 8000 --reload

web:
	cd web && npm run dev

test: data
	$(PY) -m pytest -q

demo-only:
	@test -z "$(GL_DATA_DIR)" || (echo "This one is for the demo data only: it writes into folders that are published."; exit 2)

e2e: demo-only model
	cd web && npx playwright test

report: model
	$(PY) -m growthlens.report

powerbi: model
	$(PY) -m growthlens.powerbi

weekly: data
	$(PY) -m growthlens.weekly

backup:
	$(PY) -m growthlens.backup

watch:
	@$(PY) -m growthlens.watch

weather: demo-only
	$(PY) -m growthlens.weather
	$(PY) -m growthlens.generate
	$(PY) -m growthlens.pipeline

M5_DIR ?= data/external/m5
calibrate:
	mkdir -p $(M5_DIR)
	test -f $(M5_DIR)/calendar.csv || (curl -sSL -o $(M5_DIR)/m5.zip https://github.com/Nixtla/m5-forecasts/raw/main/datasets/m5.zip && unzip -q -o $(M5_DIR)/m5.zip -d $(M5_DIR) && rm $(M5_DIR)/m5.zip)
	$(PY) research/m5_calibration.py $(M5_DIR)

frat:
	@test -n "$(FRAT)" || (echo "Usage: make frat FRAT=/path/to/breakfast-at-the-frat (folder or .xlsx)"; exit 2)
	$(PY) -m growthlens.frat $(FRAT)

tune: model
	$(PY) -m growthlens.tune

plan: model
	$(PY) -m growthlens.planner

# Evidence (open source, SQL + Markdown on DuckDB). Its DuckDB downloads extensions from
# extensions.duckdb.org the first time; NODE_USE_ENV_PROXY lets Node use a proxy if one is set.
bi-data: demo-only powerbi
	cp exports/powerbi/growthlens_bi.duckdb bi/evidence/sources/growthlens/
	cd bi/evidence && npm install --no-audit --no-fund && NODE_USE_ENV_PROXY=1 npm run sources

bi: bi-data
	cd bi/evidence && NODE_USE_ENV_PROXY=1 npm run build

bi-dev: bi-data
	cd bi/evidence && NODE_USE_ENV_PROXY=1 npm run dev
