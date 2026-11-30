# trading-sim

[![Open in Streamlit](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://daniel01-bit-trading-sim-appmain-v7x8dh.streamlit.app/)

**ภาษา:** [English](README.md) | **ภาษาไทย**

trading-sim รวมสองโปรเจกต์ทดลองเดิมเข้าด้วยกัน เพื่อตอบคำถามเดียว:

> สัญญาณจากข่าว (สภานักลงทุน LLM) สัญญาณจากราคา (กลยุทธ์ quant แบบกฎ) หรือทั้งสองรวมกัน ทำนายผลตอบแทน 5 วันข้างหน้าได้ดีกว่าการถือ SPY จริงไหม

**คำตอบตอนนี้: ยังไม่รู้** ตัวรันรายวันเริ่มเก็บข้อมูลวันที่ 27 พ.ย. 2026 และยังไม่มีสัญญาณไหนครบ 5 วัน ถ้าข้อมูลออกมาว่า "ไม่พบ edge" README นี้ก็จะเขียนตามนั้น

---

## สถานะจริง (อ่านก่อน)

| ด้าน | สถานะ |
| :--- | :--- |
| ขั้น | ขั้นที่ 3 จาก 4: ตัวรันรายวันเสร็จแล้ว กำลังเก็บข้อมูล |
| ข้อมูลที่มี | 1–2 วัน Quant: 35 สัญญาณ (30 หุ้นวันที่ 27 พ.ย. จากการรันทดสอบ และ 5 หุ้นวันที่ 30 พ.ย.) Council: ยังไม่มี รอบแรกตามเวลาคือ 30 พ.ย. 21:30 UTC (04:30 วันที่ 1 ธ.ค. เวลาไทย) Baseline: "สุ่ม" 30 และ "ทายขึ้นตลอด" 30 สัญญาณ (27 พ.ย.) รวม: 0 |
| สัญญาณที่ปิดผลแล้ว | **0** ผลชุดแรกจะครบ 5 วันราววันที่ 4 ธ.ค. 2026 จะรายงานผลเมื่อแต่ละแหล่งมีสัญญาณปิดผลครบ 30 และอีกครั้งที่ 60 |
| หลักฐานการทำนาย | **ยังไม่มี** โปรเจกต์เดิมก็ยังไม่มี (council มี 6 session ประเมินผลไปข้างหน้าแล้ว 0 รายการ) |
| เทสต์ | 73 tests ผ่านทั้งหมด ใช้ LLM จำลอง (mock) จึงตรวจได้แค่ logic ไม่ได้วัดความแม่นในการทำนาย |
| ขนาด | ~9,900 บรรทัด ไม่มีไฟล์ไหนเกิน 500 บรรทัด |
| ผู้เขียนโค้ด | AI coding assistant (Claude) เขียนเกือบทั้งหมด ผู้จัดทำกำหนดเป้าหมาย เกณฑ์วัดผล ทิศทางการออกแบบ และตรวจงาน |
| เดโม | Streamlit Community Cloud (ปุ่มด้านบน) ดูได้อย่างเดียว ไม่ต้องใช้ API key |

---

## ระบบทำงานอย่างไร

- **Council (ข่าว):** มาจาก [AI-stock-council-sim](https://github.com/daniel01-bit/AI-stock-council-sim) จัดอันดับข่าวตามความน่าเชื่อถือของแหล่งข่าวและความใหม่ แล้วให้ LLM 5 บุคลิกโหวต ถกเถียงภายใต้ข้อมูลจำกัด และโหวตใหม่ ความน่าจะเป็นคือค่าเฉลี่ย `prob_up_5d` ของโหวตรอบสุดท้าย 5 ตัว และไม่เคยเห็น technical indicators
- **Quant (ราคา):** มาจาก [mini-project-quant](https://github.com/daniel01-bit/mini-project-quant) 4 กลยุทธ์ (`trend_atr_vol`, `regime_adaptive_v5`, `cross_sectional_mom`, `buy_hold`) เลือกแบบ walk-forward รวมค่าธรรมเนียมและ slippage ใช้กลยุทธ์ที่คะแนนดีที่สุดในช่วง 70% แรก แล้วแปลงน้ำหนักถือครองล่าสุด `w` เป็น `prob_up = 0.5 + 0.25 * (2w - 1)`
- **รวม:** เฉลี่ย 50/50 ของสองฝั่ง กำหนดไว้ก่อนเห็นผล
- **Baseline:** `random` (สุ่ม prob จากช่วง [0.25, 0.75] โดยใช้หุ้นและวันที่เป็น seed) และ `always_up` (ค่าคงที่ 0.55) แหล่งสัญญาณจะนับว่ามี edge ได้ก็ต่อเมื่อชนะทั้งสองตัวนี้ด้วย

**ขอบเขต:** council รันแค่ 5 หุ้น (`TICKERS`: NVDA, AAPL, MSFT, AMD, TSLA) เพราะแต่ละรอบเสียค่า LLM ส่วน quant และ baseline รันบนหุ้นสภาพคล่องสูง 30 ตัว (`QUANT_TICKERS` เว้นว่าง = ค่าเริ่มต้น) สัญญาณ council แต่ละตัวบันทึกจำนวน token ที่ใช้ไว้ใน `meta["llm_usage"]`

ทุกแหล่งส่งออก `Signal` รูปแบบเดียวกัน (หุ้น วันที่ แหล่ง `prob_up` ความมั่นใจ ระยะเวลา) เก็บใน ledger SQLite ไฟล์เดียว พอครบ 5 วันทำการ แต่ละสัญญาณจะถูกวัดด้วย Brier score, hit-rate และผลตอบแทนส่วนเกินเทียบ SPY หลังหักค่าธรรมเนียม 0.1%

```mermaid
flowchart LR
    NEWS["ข่าวจาก yfinance"] --> C["Council: LLM 5 บุคลิก"]
    PRICE["ราคาจาก yfinance"] --> Q["Quant: 4 กลยุทธ์"]
    C --> COMB["รวม 50/50"]
    Q --> COMB
    C --> L[("Ledger (SQLite)")]
    Q --> L
    COMB --> L
    L --> E["วัดผลที่ T+5 เทียบ SPY"]
    E --> L
    L --> D["Dashboard Streamlit"]
```

ตัวรันรายวันคือ `.github/workflows/daily.yml` (จันทร์–ศุกร์ 21:30 UTC หรือ 04:30 เวลาไทย หลังตลาดสหรัฐปิด) ข้อมูลเก็บไว้ที่ branch `collected-data`

## เกณฑ์ความสำเร็จ (ตั้งไว้ก่อนเห็นผล)

- Brier score ต่ำกว่า 0.25 (เดาเหรียญ) อย่างน้อย 0.01
- Brier score ดีกว่า baseline ทั้งสองตัว (`random`, `always_up`) บนหุ้นและวันเดียวกัน
- Hit-rate มากกว่า 55% และผลตอบแทนส่วนเกินเฉลี่ยเทียบ SPY มากกว่า 0 หลังหักค่าธรรมเนียม
- วัดแบบไปข้างหน้าเท่านั้น รายงานที่ n ≥ 30 ต่อแหล่ง และอีกครั้งที่ n ≥ 60

แหล่งไหนไม่ผ่านจะรายงานว่า "ไม่พบ edge"

---

## Dashboard

มี 5 หน้า: **วันนี้** (สัญญาณของแต่ละหุ้น ตัวที่ council กับ quant เห็นต่าง กราฟราคาพร้อมจุดสัญญาณ) **Council** (โหวตและเหตุผลของแต่ละบุคลิก ข่าว สรุป debate) **Quant** (กลยุทธ์และสภาวะตลาดของแต่ละหุ้น) **Scoreboard** (ผ่าน/ไม่ผ่านตามเกณฑ์ แยกตามแหล่ง) และ **คู่มือ API key** รองรับไทย/อังกฤษ และโหมดสว่าง/มืด

| วันนี้ | Council | Scoreboard (โหมดมืด) |
| :---: | :---: | :---: |
| ![วันนี้](docs/screenshots/dashboard_today.png) | ![Council](docs/screenshots/dashboard_council.png) | ![Scoreboard](docs/screenshots/dashboard_scoreboard_dark.png) |

ภาพเหล่านี้ใช้ข้อมูลตัวอย่างในตัวแอป ซึ่งสุ่มขึ้นโดยตั้งใจ ตัวเลขในภาพจึงไม่มีความหมาย

**วิธีเปิด:**
- **ออนไลน์:** กดปุ่ม Streamlit ด้านบน
- **Windows:** ดับเบิลคลิก `run_dashboard.bat` (ต้องมี Python 3.11 ขึ้นไป ครั้งแรกจะติดตั้ง `.venv` ให้เองภายในไม่กี่นาที)
- **macOS / Linux:** `./run_dashboard.sh`

Dashboard อ่าน `TRADING_SIM_LEDGER` ถ้าไม่มีจะอ่าน `data/ledger.db` ถ้ายังไม่มีอีกจะดาวน์โหลด ledger จาก branch `collected-data` ถ้าไม่มีเลยจะแสดงข้อมูลตัวอย่างพร้อมป้ายบอกชัดเจน ดูเพิ่มที่ [`app/README.md`](app/README.md)

---

## ข้อจำกัด

- **ข้อมูลยังน้อยและใหม่มาก** council 5 หุ้น quant 30 หุ้น เพิ่งเก็บได้ไม่กี่วัน ต้องรันทุกวันอีกหลายสัปดาห์กว่าตัวเลขจะมีความหมาย
- **ไม่มีข่าวย้อนหลัง** yfinance ให้แค่ข่าวล่าสุด จึง backtest ฝั่ง council ไม่ได้ วัดได้แค่แบบไปข้างหน้า
- **ค่า LLM และโควตา** council เรียก Gemini ประมาณ 6–10 ครั้งต่อหุ้นต่อวัน บนโควตาฟรี จึงจำกัดจำนวนหุ้น
- **เทรดแบบจำลองเท่านั้น** ใช้ paper broker ในเครื่อง ยังไม่เชื่อม Alpaca หรือ Binance โดยตั้งใจ จนกว่าจะพิสูจน์ได้ว่ามี edge
- **ไม่ใช่คำแนะนำการลงทุน** เป็นโปรเจกต์วิจัย

## โครงสร้าง

```
src/trading_sim/
  signals/      Signal schema + ตัวรวมสัญญาณ 50/50
  ledger/       ที่เก็บ SQLite + API อ่านข้อมูลให้ dashboard
  evaluation/   การวัดผลและ scoreboard แยกแหล่ง
  council/      สัญญาณข่าว: จัดอันดับข่าว, council LLM 4 ขั้น, meta-judges
  quant/        สัญญาณราคา: indicators, 4 กลยุทธ์, walk-forward, สแกนหุ้น
  broker/       paper broker ในเครื่อง + circuit breaker
  daily.py      ตัวรันรายวัน (สัญญาณ -> ledger -> วัดผล)
scripts/daily_run.py
app/            Dashboard Streamlit
```

## สำหรับนักพัฒนา

```bash
pip install -e '.[dev,app]'
python -m pytest
```

รันหนึ่งวันบนเครื่อง (ต้องต่อเน็ตเข้า Yahoo Finance ได้):

```bash
GEMINI_API_KEY=... python scripts/daily_run.py          # council + quant + รวม
python scripts/daily_run.py --no-council                  # quant อย่างเดียว
```

ตัวรันตามเวลาต้องใส่ repository secret ชื่อ `GEMINI_API_KEY` ถ้าไม่มีจะบันทึกแค่สัญญาณ quant
