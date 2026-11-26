"""Генератор дашбордів Grafana «Енергосистема» (інвертор MUST + JK BMS, InfluxDB 1.8).

Запуск:  python tools/build_energy_dashboard.py
Результат:
  dashboards/energy-system.json   — повний дашборд для комп'ютера
  dashboards/energy-mobile.json   — компактний дашборд для телефона

Джерела даних в InfluxDB (база ups):
  logs — інвертор, раз на хвилину (ac = 0, коли мережі немає)
  bms  — JK BMS через ESP32, раз на 10 с

Принципи оформлення:
  * один колір на сутність: навантаження — синій, батарея — помаранчевий, мережа — бірюзовий;
  * значення в плитках — кольором тексту; статусні кольори (червоний/жовтий) лише для тривог;
  * жодних графіків із двома осями; деталі — у згорнутих розділах.
"""
import json
import os

DS = {"type": "influxdb", "uid": "PBDC07BC01591819D"}
TZ = "tz('Europe/Kiev')"

# Палітра (категоріальні слоти 1–4 для темної теми + статусні кольори)
C_LOAD = "#3987e5"   # навантаження
C_BATT = "#d95926"   # батарея
C_GRID = "#199e70"   # мережа
C_EXTRA = "#c98500"  # 4-та серія (температура інвертора)
C_MUTED = "#6e6e6a"  # нейтральний (діапазони, допоміжне)
S_CRIT = "#d03b3b"
S_WARN = "#fab219"
TEXT = "text"

# Одиниці (українською)
U_W, U_V, U_A, U_MV = "suffix: Вт", "suffix: В", "suffix: А", "suffix: мВ"
U_KWH, U_H, U_C, U_AH, U_MOHM = "suffix: кВт·год", "suffix: год", "suffix: °C", "suffix: А·год", "suffix: мОм"

LOGS = 'FROM "logs" WHERE $timeFilter'
BMS = 'FROM "bms" WHERE $timeFilter'
CELLS = range(1, 9)


class Ids:
    def __init__(self):
        self.n = 0

    def __call__(self):
        self.n += 1
        return self.n


nid = Ids()


# ---------------------------------------------------------------- будівельні блоки
def q(sql, ref="A", fmt="time_series"):
    # alias $col прибирає префікс «bms.»/«logs.» з назв серій
    return {"datasource": DS, "refId": ref, "rawQuery": True, "query": sql, "resultFormat": fmt, "alias": "$col"}


def qs(*sqls):
    return [q(s, chr(ord("A") + i)) for i, s in enumerate(sqls)]


def steps(*pairs):
    return {"mode": "absolute", "steps": [{"color": c, "value": v} for c, v in pairs]}


def fixed(c):
    return {"mode": "fixed", "fixedColor": c}


def row(title, y, collapsed=False, panels=None):
    return {"type": "row", "id": nid(), "title": title, "collapsed": collapsed,
            "gridPos": {"h": 1, "w": 24, "x": 0, "y": y}, "panels": panels or []}


def base(ptype, title, pos, targets, desc=""):
    x, y, w, h = pos
    return {"type": ptype, "id": nid(), "title": title, "description": desc, "datasource": DS,
            "gridPos": {"h": h, "w": w, "x": x, "y": y}, "targets": targets}


def ov_name(name, *props):
    return {"matcher": {"id": "byName", "options": name}, "properties": list(props)}


def ov_ref(ref, *props):
    return {"matcher": {"id": "byFrameRefID", "options": ref}, "properties": list(props)}


def prop(pid, value):
    return {"id": pid, "value": value}


def stat(title, pos, targets, unit, decimals=0, color=None, thr=None, spark=True, mappings=None,
         overrides=None, desc="", value_size=None, name_size=None, show_name=False):
    """Плитка. Значення — кольором тексту (або статусним через thr); спарклайн — кольором сутності."""
    p = base("stat", title, pos, targets, desc)
    defaults = {"unit": unit, "decimals": decimals, "mappings": mappings or [],
                "thresholds": thr or steps((TEXT, None)),
                "color": {"mode": "thresholds"} if thr else fixed(color or C_MUTED)}
    p["fieldConfig"] = {"defaults": defaults, "overrides": overrides or []}
    text = {}
    if value_size:
        text["valueSize"] = value_size
    if name_size:
        text["titleSize"] = name_size
    p["options"] = {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                    "colorMode": "value" if thr else "none",
                    "graphMode": "area" if spark else "none", "justifyMode": "auto",
                    "textMode": "value_and_name" if show_name else "value", "orientation": "auto",
                    "wideLayout": True, "showPercentChange": False, "text": text}
    return p


def bargauge(title, pos, targets, unit, mn, mx, thr, decimals=None, orient="vertical", desc="", mode="basic"):
    p = base("bargauge", title, pos, targets, desc)
    d = {"unit": unit, "min": mn, "max": mx, "thresholds": thr, "color": {"mode": "thresholds"}}
    if decimals is not None:
        d["decimals"] = decimals
    p["fieldConfig"] = {"defaults": d, "overrides": []}
    p["options"] = {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                    "orientation": orient, "displayMode": mode, "valueMode": "text", "namePlacement": "auto",
                    "showUnfilled": True, "sizing": "auto", "minVizHeight": 10, "minVizWidth": 8,
                    "maxVizHeight": 300, "text": {"valueSize": 12, "titleSize": 12}}
    return p


def ts(title, pos, targets, unit, decimals=0, overrides=None, fill=10, bars=False, stack=False,
       legend="list", calcs=None, interval=None, time_from=None, color=None, mn=None, mx=None,
       thr=None, thr_style="off", desc="", span=180000, show_legend=True, soft_min=None):
    p = base("timeseries", title, pos, targets, desc)
    custom = {"drawStyle": "bars" if bars else "line", "lineWidth": 2, "lineInterpolation": "smooth",
              "fillOpacity": 85 if bars else fill, "gradientMode": "opacity" if not bars else "none",
              "showPoints": "never", "spanNulls": False if bars else span, "insertNulls": False,
              "stacking": {"mode": "normal" if stack else "none", "group": "A"},
              "thresholdsStyle": {"mode": thr_style}, "axisBorderShow": False, "axisPlacement": "auto",
              "barAlignment": 0, "barWidthFactor": 0.7, "pointSize": 5,
              "axisSoftMin": soft_min, "lineStyle": {"fill": "solid"}}
    d = {"unit": unit, "decimals": decimals, "custom": custom, "color": color or fixed(C_MUTED),
         "thresholds": thr or steps(("transparent", None))}
    if mn is None and bars:
        mn = 0  # стовпчики завжди від нуля, інакше висота бреше
    if mn is not None:
        d["min"] = mn
    if mx is not None:
        d["max"] = mx
    p["fieldConfig"] = {"defaults": d, "overrides": overrides or []}
    p["options"] = {"legend": {"displayMode": legend, "placement": "bottom", "showLegend": show_legend,
                               "calcs": calcs or []},
                    "tooltip": {"mode": "multi", "sort": "none", "hideZeros": False}}
    if interval:
        p["interval"] = interval
    if time_from:
        # Період видно із заголовка/осі; бейдж «Last N days» лише з'їдає місце в заголовку
        p["timeFrom"] = time_from
        p["hideTimeOverride"] = True
    return p


def grid_timeline(pos):
    p = base("state-timeline", "Мережа", pos,
             qs(f'SELECT max("ac") AS "Мережа" {LOGS} GROUP BY time($__interval) fill(previous)'),
             desc="Наявність напруги на вході інвертора. Червоне — відключення.")
    p["interval"] = "1m"
    p["fieldConfig"] = {"defaults": {
        "mappings": [{"type": "range", "options": {"from": -1, "to": 99.9, "result": {"text": "Немає світла", "color": S_CRIT}}},
                     {"type": "range", "options": {"from": 100, "to": 500, "result": {"text": "Є мережа", "color": C_GRID}}}],
        "color": {"mode": "thresholds"}, "thresholds": steps((S_CRIT, None), (C_GRID, 100)),
        "displayName": " ",  # без підпису рядка зліва — назва вже в заголовку панелі
        "custom": {"fillOpacity": 55, "lineWidth": 0, "hideFrom": {"legend": True}}}, "overrides": []}
    p["options"] = {"mergeValues": True, "showValue": "never", "alignValue": "center", "rowHeight": 0.8,
                    "legend": {"showLegend": False, "displayMode": "list", "placement": "bottom"},
                    "tooltip": {"mode": "single", "sort": "none"}}
    return p


# ---------------------------------------------------------------- спільні запити
Q_SOC = f'SELECT last("soc") AS "Заряд" {BMS}'
Q_BATT = f'SELECT mean("power") AS "Батарея" {BMS} GROUP BY time($__interval) fill(null)'
Q_LOAD = f'SELECT mean("output_w") AS "Навантаження" {LOGS} GROUP BY time($__interval) fill(null)'
# Прогноз часу: обидва рахуються завжди, а від'ємний (не той напрямок) відкидається трансформацією.
Q_TO_EMPTY = 'SELECT last("capacity_remaining") / (0 - mean("current")) AS "До розряду" FROM "bms" WHERE time > now() - 10m'
Q_TO_FULL = ('SELECT (last("capacity_nominal") - last("capacity_remaining")) / mean("current") AS "До повного заряду" '
             'FROM "bms" WHERE time > now() - 10m')
# Обидві серії → рядки (Metric, Value), від'ємний прогноз відкидається; підпис береться з Metric.
FORECAST_TX = [{"id": "seriesToRows", "options": {}},
               {"id": "filterByValue", "options": {"type": "exclude", "match": "any", "filters": [
                   {"fieldName": "Value", "config": {"id": "lower", "options": {"value": 0}}}]}}]
Q_GRID = f'SELECT max("ac") AS "Мережа" {LOGS} GROUP BY time($__interval) fill(previous)'
# Запас енергії в батареї: залишок ємності (А·год) × напруга (В) / 1000 = кВт·год
Q_ENERGY = f'SELECT last("capacity_remaining") * last("voltage") / 1000 AS "Енергія" {BMS}'
Q_ENERGY_TS = (f'SELECT mean("capacity_remaining") * mean("voltage") / 1000 AS "Енергія" {BMS} '
               'GROUP BY time($__interval) fill(null)')
Q_DELTA = f'SELECT max("cell_delta") * 1000 AS "Розбаланс" {BMS} GROUP BY time($__interval) fill(null)'

SUB_E = ('(SELECT non_negative_difference(last("discharge")) AS d, max("ac") AS ac FROM "logs" '
         'WHERE $timeFilter GROUP BY time(1m) fill(none))')
Q_E_GRID = f'SELECT sum("d") / 10 AS "Від мережі" FROM {SUB_E} WHERE "ac" >= 100 AND $timeFilter GROUP BY time(1d) fill(0) {TZ}'
Q_E_BATT = f'SELECT sum("d") / 10 AS "Від батареї" FROM {SUB_E} WHERE "ac" < 100 AND $timeFilter GROUP BY time(1d) fill(0) {TZ}'
Q_OUTAGE = f'SELECT count("ac") / 60 AS "Без світла" FROM "logs" WHERE "ac" < 100 AND $timeFilter GROUP BY time(1d) fill(0) {TZ}'
SUB_B = '(SELECT mean("power") AS p FROM "bms" WHERE $timeFilter GROUP BY time(1m) fill(none))'
Q_B_IN = f'SELECT sum("p") / 60000 AS "Заряджено" FROM {SUB_B} WHERE "p" > 0 AND $timeFilter GROUP BY time(1d) fill(0) {TZ}'
Q_B_OUT = f'SELECT sum("p") / -60000 AS "Розряджено" FROM {SUB_B} WHERE "p" < 0 AND $timeFilter GROUP BY time(1d) fill(0) {TZ}'

OV_ENERGY = ov_name("Енергія", prop("unit", U_KWH), prop("decimals", 1), prop("thresholds", steps((TEXT, None))))
THR_SOC = steps((S_CRIT, None), (S_WARN, 20), (TEXT, 35))
THR_HOURS = steps((S_CRIT, None), (S_WARN, 3), (TEXT, 6))
THR_DELTA = steps((TEXT, None), (S_WARN, 20), (S_CRIT, 50))
def _hours_mappings():
    """Прогноз у годинах → текст «≈ 25 хв» / «1 год 30 хв» / «2 доби 3 год».
    Grafana не вміє форматувати тривалість українською, тому — діапазонні мапінги:
    до години крок 5 хв, до доби — 10 хв, далі — 1 год; понад 200 год — «—»."""
    def txt(m):
        if m < 60:
            return f"≈ {max(m, 1)} хв" if m >= 5 else "< 5 хв"
        h, mm = divmod(m, 60)
        if h >= 24:
            d, h = divmod(h, 24)
            days = f"{d} " + ("доба" if d == 1 else "доби" if d < 5 else "діб")
            return f"{days} {h} год" if h else days
        return f"{h} год {mm} хв" if mm else f"{h} год"
    maps, m = [], 0
    while m < 200 * 60:
        step = 5 if m < 60 else 10 if m < 24 * 60 else 60
        lo, hi = (m - step / 2, m + step / 2) if m else (0, step / 2)
        maps.append({"type": "range", "options": {"from": lo / 60, "to": hi / 60 - 1e-9,
                                                  "result": {"text": txt(m), "color": TEXT}}})
        m += step
    maps.append({"type": "range", "options": {"from": 200, "to": 1e12, "result": {"text": "—", "color": TEXT}}})
    return maps


MAP_HOURS = _hours_mappings()

MAP_GRID = [{"type": "range", "options": {"from": -1, "to": 99.9, "result": {"text": "Немає", "color": S_CRIT}}},
            {"type": "range", "options": {"from": 100, "to": 500, "result": {"text": "Є", "color": TEXT}}}]


def forecast_stat(pos, value_size=None):
    """«До розряду N год» під час розряду або «До повного заряду N год» під час заряду."""
    p = base("stat", "Прогноз", pos, qs(Q_TO_EMPTY, Q_TO_FULL),
             "За середнім струмом за 10 хв: при розряді — залишок / струм, при заряді — (номінал − залишок) / струм")
    p["transformations"] = FORECAST_TX
    p["fieldConfig"] = {"defaults": {"unit": U_H, "decimals": 1, "mappings": MAP_HOURS,
                                     "displayName": "${__data.fields.Metric}",
                                     "color": {"mode": "thresholds"}, "thresholds": steps((TEXT, None))},
                        "overrides": []}
    p["options"] = {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": True},
                    "colorMode": "value", "graphMode": "none", "justifyMode": "auto",
                    "textMode": "value_and_name", "orientation": "auto", "wideLayout": True,
                    "showPercentChange": False, "text": {"titleSize": 13, **({"valueSize": value_size} if value_size else {})}}
    return p


# Потужність батареї без знака: «Заряджається N Вт» або «Розряджається N Вт»; < 10 Вт — «У спокої».
Q_CHG = f'SELECT last("power") AS "Заряджається" {BMS}'
Q_DIS = f'SELECT last("power") * -1 AS "Розряджається" {BMS}'
BATT_TX = [{"id": "seriesToRows", "options": {}},
           {"id": "filterByValue", "options": {"type": "exclude", "match": "any", "filters": [
               {"fieldName": "Value", "config": {"id": "lower", "options": {"value": 10}}}]}}]


def battery_stat(pos, title="Батарея", value_size=None):
    p = base("stat", title, pos, qs(Q_CHG, Q_DIS),
             "Потужність, з якою енергія заходить у батарею (заряд) або виходить з неї (розряд), за даними JK BMS")
    p["transformations"] = BATT_TX
    p["fieldConfig"] = {"defaults": {"unit": U_W, "decimals": 0, "noValue": "У спокої",
                                     "displayName": "${__data.fields.Metric}",
                                     "color": {"mode": "thresholds"}, "thresholds": steps((TEXT, None))},
                        "overrides": []}
    p["options"] = {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": True},
                    "colorMode": "value", "graphMode": "none", "justifyMode": "auto",
                    "textMode": "value_and_name", "orientation": "auto", "wideLayout": True,
                    "showPercentChange": False,
                    "text": {"titleSize": 13, **({"valueSize": value_size} if value_size else {})}}
    return p


def kpi_row(y, h=4):
    """6 плиток «зараз» в один ряд (на телефоні кожна стає на всю ширину — тому там інший макет)."""
    w = 4
    return [
        stat("Заряд", (0, y, w, h),
             qs(f'SELECT mean("soc") AS "Заряд" {BMS} GROUP BY time($__interval) fill(null)', Q_ENERGY_TS),
             "percent", thr=THR_SOC, overrides=[OV_ENERGY],
             desc="SOC з JK BMS і запас енергії: залишок ємності (А·год) × напруга батареї"),
        battery_stat((4, y, w, h)),
        stat("Навантаження", (8, y, w, h), qs(Q_LOAD), U_W, color=C_LOAD, desc="Вихід інвертора"),
        stat("Мережа", (12, y, w, h), qs(Q_GRID), U_V, thr=steps((S_CRIT, None), (TEXT, 100)), mappings=MAP_GRID,
             desc="Є/немає напруги на вході інвертора; спарклайн — напруга мережі"),
        forecast_stat((16, y, w, h)),
        stat("Розбаланс комірок", (20, y, w, h), qs(Q_DELTA), U_MV, thr=THR_DELTA,
             desc="Різниця між найвищою і найнижчою коміркою"),
    ]


def flow_chart(pos, show_legend=True):
    return ts("Навантаження і батарея", pos, qs(Q_LOAD, Q_BATT), U_W, interval="1m",
              overrides=[ov_name("Навантаження", prop("color", fixed(C_LOAD))),
                         ov_name("Батарея", prop("color", fixed(C_BATT)))],
              thr=steps(("transparent", None), (C_MUTED, 0)), thr_style="line", show_legend=show_legend,
              desc="Батарея: вище нуля — заряд, нижче — розряд")


def energy_bars(pos, show_legend=True):
    return ts("Споживання за добу · 14 днів", pos, qs(Q_E_GRID, Q_E_BATT), U_KWH, decimals=1, bars=True, stack=True,
              time_from="14d", show_legend=show_legend,
              overrides=[ov_name("Від мережі", prop("color", fixed(C_GRID))),
                         ov_name("Від батареї", prop("color", fixed(C_BATT)))],
              desc="Енергія, віддана навантаженню (лічильник інвертора), за джерелом")


def outage_bars(pos, days="14d"):
    return ts("Без світла · 14 днів", pos, qs(Q_OUTAGE), U_H, decimals=1, bars=True, time_from=days,
              color=fixed(S_CRIT), show_legend=False, desc="Скільки годин на добу не було мережі")


def section(P, title, y, children):
    """Розгорнутий розділ: заголовок-рядок і його панелі на верхньому рівні. Повертає наступний y."""
    P.append(row(title, y))
    P.extend(children)
    return max(c["gridPos"]["y"] + c["gridPos"]["h"] for c in children)


# ================================================================ ДЕСКТОП
def desktop():
    P = []
    y = 0
    P += kpi_row(y); y += 4
    P.append(grid_timeline((0, y, 24, 3))); y += 3
    P.append(flow_chart((0, y, 16, 9)))
    P.append(ts("Заряд батареї", (16, y, 8, 9),
                qs(f'SELECT mean("soc") AS "Заряд" {BMS} GROUP BY time($__interval) fill(null)'),
                "percent", mn=0, mx=100, fill=18, color=fixed(C_BATT), show_legend=False,
                thr=steps(("transparent", None), (S_CRIT, 20)), thr_style="dashed",
                desc="Пунктир — 20 %"))
    y += 9
    P.append(energy_bars((0, y, 12, 7)))
    P.append(outage_bars((12, y, 6, 7)))
    P.append(ts("Батарея за добу · 14 днів", (18, y, 6, 7), qs(Q_B_IN, Q_B_OUT), U_KWH, decimals=None, bars=True,
                time_from="14d", overrides=[ov_name("Заряджено", prop("color", fixed(C_GRID))),
                                            ov_name("Розряджено", prop("color", fixed(C_BATT)))],
                desc="Скільки енергії зайшло в батарею і вийшло з неї (JK BMS)"))
    y += 7

    # --- Батарея і комірки (згорнуто)
    by = y + 1
    cells = [
        ts("Комірки: діапазон і середнє", (0, by, 12, 8),
           qs(f'SELECT max("cell_max") AS "Макс", mean("cell_avg") AS "Середня", min("cell_min") AS "Мін" {BMS} GROUP BY time($__interval) fill(null)'),
           U_V, decimals=3, fill=0,
           overrides=[ov_name("Макс", prop("color", fixed(C_MUTED)), prop("custom.fillBelowTo", "Мін"),
                              prop("custom.fillOpacity", 22), prop("custom.lineWidth", 1)),
                      ov_name("Мін", prop("color", fixed(C_MUTED)), prop("custom.lineWidth", 1)),
                      ov_name("Середня", prop("color", fixed(C_BATT)))],
           
           desc="Сіра смуга — від найнижчої до найвищої комірки"),
        ts("Розбаланс", (12, by, 6, 8), qs(Q_DELTA), U_MV, fill=15, color=fixed(C_BATT), mn=0, soft_min=0,
           thr=steps(("transparent", None), (S_WARN, 20), (S_CRIT, 50)), thr_style="dashed", show_legend=False,
           desc="Пунктир: 20 мВ — варто стежити, 50 мВ — погано"),
        bargauge("Комірки зараз", (18, by, 6, 8),
                 qs("SELECT " + ", ".join(f'last("cell{i:02d}") AS "{i}"' for i in CELLS) + f" {BMS}"),
                 U_V, 3.0, 3.6, steps((S_CRIT, None), (C_MUTED, 3.05), (S_CRIT, 3.6)), 3),
        ts("Струм батареї", (0, by + 8, 12, 7), qs(f'SELECT mean("current") AS "Струм" {BMS} GROUP BY time($__interval) fill(null)'),
           U_A, decimals=1, fill=12, color=fixed(C_BATT), show_legend=False,
           thr=steps(("transparent", None), (C_MUTED, 0)), thr_style="line", desc="Плюс — заряд, мінус — розряд"),
        ts("Напруга батареї", (12, by + 8, 12, 7), qs(f'SELECT mean("voltage") AS "BMS" {BMS} GROUP BY time($__interval) fill(null)',
                                                     f'SELECT mean("bat_volts") AS "Інвертор" {LOGS} GROUP BY time($__interval) fill(null)'),
           U_V, decimals=2, fill=0, interval="1m",
           overrides=[ov_name("BMS", prop("color", fixed(C_BATT))), ov_name("Інвертор", prop("color", fixed(C_MUTED)),
                                                                            prop("custom.lineStyle", {"fill": "dash", "dash": [6, 4]}))]),
        ts("Температури", (0, by + 15, 16, 7),
           [q(f'SELECT mean("temp1") AS "Батарея 1", mean("temp2") AS "Батарея 2", mean("temp_mos") AS "BMS" {BMS} GROUP BY time($__interval) fill(null)', "A"),
            q(f'SELECT mean("temp") AS "Інвертор" {LOGS} GROUP BY time($__interval) fill(null)', "B")],
           U_C, decimals=1, fill=0, interval="1m",
           overrides=[ov_name("Батарея 1", prop("color", fixed(C_LOAD))), ov_name("Батарея 2", prop("color", fixed(C_BATT))),
                      ov_name("BMS", prop("color", fixed(C_GRID))), ov_name("Інвертор", prop("color", fixed(C_EXTRA)))]),
        bargauge("Опір з'єднань", (16, by + 15, 8, 7),
                 qs("SELECT " + ", ".join(f'last("r{i:02d}") * 1000 AS "{i}"' for i in CELLS) + f" {BMS}"),
                 U_MOHM, 0, 150, steps((C_MUTED, None), (S_WARN, 90), (S_CRIT, 120)), 0,
                 desc="Опір дротів від BMS до комірок; ріст — ознака ослаблого контакту"),
    ]
    y = section(P, "Батарея і комірки", y, cells)

    # --- Мережа і споживання (згорнуто)
    gy = y + 1
    grid = [
        ts("Напруга мережі", (0, gy, 16, 7),
           qs(f'SELECT mean("ac") AS "Напруга" FROM "logs" WHERE "ac" > 100 AND $timeFilter GROUP BY time($__interval) fill(null)'),
           U_V, interval="1m", fill=8, color=fixed(C_GRID), span=False, show_legend=False,
           thr=steps(("transparent", None), (S_WARN, 207), ("transparent", 208), (S_WARN, 253)), thr_style="dashed",
           desc="Пунктир — межі норми 207…253 В"),
        ts("Навантаження, % від номіналу", (16, gy, 8, 7),
           qs(f'SELECT mean("load_percent") AS "Навантаження" {LOGS} GROUP BY time($__interval) fill(null)'),
           "percent", interval="1m", fill=8, color=fixed(C_LOAD), mn=0, show_legend=False),
        energy_bars((0, gy + 7, 16, 7)),
        outage_bars((16, gy + 7, 8, 7), days="30d"),
    ]
    grid[2]["timeFrom"] = "60d"
    grid[2]["title"] = "Споживання за добу (60 днів)"
    grid[3]["title"] = "Без світла за добу (30 днів)"
    y = section(P, "Мережа і споживання — історія", y, grid)

    # --- Здоров'я (згорнуто)
    hy = y + 1
    health = [
        stat("Цикли", (0, hy, 4, 4), qs(f'SELECT last("cycles") {BMS}'), "none", spark=False),
        stat("Здоров'я (SOH)", (4, hy, 4, 4), qs(f'SELECT last("soh") {BMS}'), "percent", spark=False,
             thr=steps((S_CRIT, None), (S_WARN, 70), (TEXT, 85))),
        stat("Залишок / номінал", (8, hy, 6, 4),
             [q(f'SELECT last("capacity_remaining") AS "Залишок" {BMS}', "A"),
              q(f'SELECT last("capacity_nominal") AS "Номінал" {BMS}', "B")], U_AH, spark=False, show_name=True),
        stat("Пройшло через батарею", (14, hy, 5, 4), qs(f'SELECT last("cycle_capacity") {BMS}'), U_AH, spark=False),
        stat("Помилки BMS", (19, hy, 5, 4), qs(f'SELECT last("errors") {BMS}'), "none", spark=False,
             thr=steps((S_CRIT, None)), mappings=[{"type": "value", "options": {"0": {"text": "Немає", "color": TEXT}}}]),
        ts("Сигнал BLE і Wi-Fi", (0, hy + 4, 24, 6),
           qs(f'SELECT mean("ble_rssi") AS "BLE до BMS" FROM "bms" WHERE "ble_rssi" > -100 AND "ble_rssi" < 0 AND $timeFilter GROUP BY time($__interval) fill(null)',
              f'SELECT mean("wifi_rssi") AS "Wi-Fi ESP32" {BMS} GROUP BY time($__interval) fill(null)'),
           "dBm", fill=0, overrides=[ov_name("BLE до BMS", prop("color", fixed(C_BATT))),
                                     ov_name("Wi-Fi ESP32", prop("color", fixed(C_LOAD)))]),
    ]
    y = section(P, "Здоров'я батареї і зв'язку", y, health)
    return P


# ================================================================ ТЕЛЕФОН
def mobile():
    """На телефоні Grafana ставить кожну панель на всю ширину, тож тут мінімум панелей,
    а «зараз» — одна плитка з кількома значеннями (вона розкладається сіткою)."""
    P = []
    y = 0
    now = base("stat", "Зараз", (0, y, 24, 7),
               [q(f'SELECT last("ac") AS "Мережа" {LOGS}', "E"),
                q(Q_SOC, "A"),
                q(Q_ENERGY, "D"),
                q(f'SELECT last("output_w") AS "Навантаження" {LOGS}', "C"),
                ])
    now["fieldConfig"] = {"defaults": {"unit": U_W, "decimals": 0, "color": {"mode": "thresholds"},
                                       "thresholds": steps((TEXT, None)), "mappings": []},
                          "overrides": [ov_ref("A", prop("unit", "percent"), prop("thresholds", THR_SOC)),
                                        OV_ENERGY,
                                        ov_ref("E", prop("unit", U_V), prop("mappings", MAP_GRID),
                                               prop("thresholds", steps((S_CRIT, None), (TEXT, 100))))]}
    now["options"] = {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                      # список «назва ліворуч — значення праворуч»: на вузькому екрані не обрізається
                      "colorMode": "value", "graphMode": "none", "justifyMode": "auto",
                      "textMode": "value_and_name", "orientation": "horizontal", "wideLayout": True,
                      "showPercentChange": False, "text": {"titleSize": 14, "valueSize": 22}}
    P.append(now); y += 7
    bt = battery_stat((0, y, 24, 2), title="", value_size=22)
    P.append(bt); y += 2
    fc = forecast_stat((0, y, 24, 2), value_size=22)
    fc["title"] = ""
    P.append(fc); y += 2
    P.append(grid_timeline((0, y, 24, 3))); y += 3
    P.append(flow_chart((0, y, 24, 7))); y += 7
    P.append(energy_bars((0, y, 24, 6))); y += 6
    P.append(outage_bars((0, y, 24, 5))); y += 5
    return P


def dashboard(uid, title, desc, panels, links, time_from="now-24h"):
    return {
        "uid": uid, "title": title, "description": desc,
        "tags": ["energy", "inverter", "bms"], "timezone": "browser", "editable": True,
        "graphTooltip": 1, "refresh": "30s",
        "time": {"from": time_from, "to": "now"},
        "timepicker": {"refresh_intervals": ["10s", "30s", "1m", "5m", "15m"]},
        "schemaVersion": 41, "fiscalYearStartMonth": 0, "liveNow": False,
        "templating": {"list": []},
        "annotations": {"list": [{"builtIn": 1, "datasource": {"type": "grafana", "uid": "-- Grafana --"},
                                  "enable": True, "hide": True, "iconColor": "rgba(0, 211, 255, 1)",
                                  "name": "Annotations & Alerts", "type": "dashboard"}]},
        "links": links, "panels": panels,
    }


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
out_dir = os.path.join(ROOT, "dashboards")
os.makedirs(out_dir, exist_ok=True)

L_DESK = {"title": "Повна версія", "type": "link", "url": "/d/energy-system", "icon": "dashboard"}
L_MOB = {"title": "Для телефона", "type": "link", "url": "/d/energy-mobile", "icon": "dashboard"}
L_OLD = {"title": "Home (старий)", "type": "link", "url": "/d/6nZlWpK4k", "icon": "dashboard"}

nid.n = 0
desk = dashboard("energy-system", "Енергосистема",
                 "Інвертор MUST PV1800 + JK BMS: стан, мережа, енергопотік, комірки, енергія по днях",
                 desktop(), [L_MOB, L_OLD])
nid.n = 0
mob = dashboard("energy-mobile", "Енергосистема · телефон",
                "Компактна версія для телефона", mobile(), [L_DESK], time_from="now-12h")


# ---------------------------------------------------------------- клік по плитці → графік на весь екран
def all_panels(d):
    for p in d["panels"]:
        yield p
        for c in p.get("panels", []):
            yield c


DESK_IDS = {p["title"]: p["id"] for p in all_panels(desk)}


def chart_link(title):
    """Посилання, що відкриває панель повної версії на весь екран з тим самим проміжком часу."""
    return [{"title": f"Графік: {title}", "targetBlank": False,
             "url": f"/d/energy-system/?viewPanel=panel-{DESK_IDS[title]}&${{__url_time_range}}"}]


TILE_TO_CHART = {
    "Заряд": "Заряд батареї",
    "Батарея": "Навантаження і батарея",
    "Навантаження": "Навантаження і батарея",
    "Мережа": "Напруга мережі",
    "Прогноз": "Заряд батареї",
    "Розбаланс комірок": "Комірки: діапазон і середнє",
    "Без світла за добу": "Без світла за добу (30 днів)",
    "Споживання за добу": "Споживання за добу (60 днів)",
}
for p in all_panels(desk):
    if p["type"] == "stat" and p["title"] in TILE_TO_CHART:
        p["fieldConfig"]["defaults"]["links"] = chart_link(TILE_TO_CHART[p["title"]])

for p in all_panels(mob):
    if p["title"] == "Зараз":
        refmap = {"E": "Напруга мережі", "A": "Заряд батареї", "D": "Заряд батареї", "C": "Навантаження і батарея",
                  }
        for ref, t in refmap.items():
            o = next((o for o in p["fieldConfig"]["overrides"] if o["matcher"]["options"] == ref), None)
            if not o:
                o = ov_ref(ref)
                p["fieldConfig"]["overrides"].append(o)
            o["properties"].append(prop("links", chart_link(t)))
    elif p["title"] == "" and p["type"] == "stat":
        is_batt = "Заряджається" in p["targets"][0]["query"]
        p["fieldConfig"]["defaults"]["links"] = chart_link("Навантаження і батарея" if is_batt else "Заряд батареї")
    elif p["title"] == "Мережа":
        p["fieldConfig"]["defaults"]["links"] = chart_link("Напруга мережі")
    elif p["title"].startswith("Споживання"):
        p["fieldConfig"]["defaults"]["links"] = chart_link("Споживання за добу (60 днів)")
    elif p["title"].startswith("Без світла"):
        p["fieldConfig"]["defaults"]["links"] = chart_link("Без світла за добу (30 днів)")

for name, d in (("energy-system.json", desk), ("energy-mobile.json", mob)):
    path = os.path.join(out_dir, name)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=2)
    print(f"OK: dashboards/{name}")
