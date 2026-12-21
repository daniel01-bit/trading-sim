"""How to use: a short guide to every page, in Thai and English."""

from __future__ import annotations

import streamlit as st

from app import theme
from app.i18n import lang, tr


def t(en: str, th: str) -> str:
    return th if lang() == "th" else en


st.title(t("How to use this site", "คู่มือการใช้งานเว็บนี้"))
st.caption(t(
    "trading-sim tests whether an AI council (several AI personas that read the news and debate) and simple "
    "price-only strategies (Quant) can predict which way a stock moves. Every prediction is written down first and "
    "scored against the real price later. It is a research project, not investment advice.",
    "trading-sim ทดสอบว่า AI council (AI หลายบทบาทที่อ่านข่าวแล้วถกกัน) กับกลยุทธ์ที่ดูแค่ราคา (Quant) "
    "ทายทิศทางหุ้นได้ดีจริงไหม ทุกการทายถูกบันทึกไว้ก่อน แล้วค่อยเทียบกับราคาจริงทีหลัง "
    "เป็นโปรเจกต์ทดลอง ไม่ใช่คำแนะนำการลงทุน",
))

with st.container(key="sheet_guide_start"):
    theme.sheet_head(t("Start in 3 steps", "เริ่มใช้ใน 3 ขั้น"))
    st.markdown(t(
        "1. **Pick your stocks** on **Today** under *My stocks* (up to 5). Type a symbol such as `NVDA` or "
        "`PTT.BK`, or open *Add by group*. Every page then shows only these stocks, and the page link "
        "remembers them (`?w=NVDA,AAPL`), so you can bookmark it.\n"
        "2. **Put an API key** in the sidebar under *API key* (Gemini, OpenAI, Anthropic, or a local Ollama). "
        "It stays in this browser tab only and is never saved. See **API key guide** for where to get one.\n"
        "3. **Press *Ask the AI council*** on Today, or **Run council** on the Council page. It runs one stock at "
        "a time (about 1 to 3 minutes each) and keeps going if you switch pages. The answer shows as "
        "BUY / HOLD / SELL / WAIT.",
        "1. **เลือกหุ้นที่สนใจ** ที่หน้า **วันนี้** ในช่อง *หุ้นที่ฉันสนใจ* (สูงสุด 5 ตัว) พิมพ์ชื่อย่อ เช่น `NVDA` "
        "หรือ `PTT.BK` หรือเปิด *เพิ่มตามกลุ่ม* หลังจากนั้นทุกหน้าจะแสดงแค่หุ้นเหล่านี้ "
        "และลิงก์ของหน้าจะจำไว้ให้ (`?w=NVDA,AAPL`) กดบุ๊กมาร์กเก็บไว้ได้\n"
        "2. **ใส่ API key** ที่แถบซ้ายในหัวข้อ *API key* (Gemini, OpenAI, Anthropic หรือ Ollama ในเครื่อง) "
        "key อยู่แค่ในแท็บเบราว์เซอร์นี้ ไม่ถูกบันทึก ดูวิธีขอ key ได้ที่ **คู่มือ API key**\n"
        "3. **กด *ให้ AI วิเคราะห์*** ที่หน้าวันนี้ หรือ **รัน Council** ที่หน้า Council ระบบจะวิเคราะห์ทีละตัว "
        "(ตัวละประมาณ 1–3 นาที) สลับไปหน้าอื่นได้ ไม่หยุดรัน ผลจะออกมาเป็น ซื้อ / ถือ / ขาย / รอดูก่อน",
    ))

with st.container(key="sheet_guide_pages"):
    theme.sheet_head(t("What each page is for", "แต่ละหน้ามีไว้ทำอะไร"))
    pages = [
        (tr("nav_today"), t(
            "Start with the one line marked Today: it says what, if anything, the board asks you to do. Below it, "
            "each stock's signal, trade plan and price. Tap a stock for its chart with entry, targets and stop, a "
            "before-you-buy checklist, and what an amount you type would make or lose at the stop and targets. "
            "Words such as R, P50 or edge are explained under Words used here in the sidebar.",
            "เริ่มจากบรรทัด 'วันนี้' ซึ่งบอกว่าวันนี้ควรทำอะไรหรือไม่ต้องทำอะไร ด้านล่างเป็นสัญญาณ แผนเทรด และราคาของ"
            "แต่ละหุ้น แตะหุ้นเพื่อดูกราฟพร้อมเส้นราคาเข้า เป้า และ stop เช็กลิสต์ก่อนตัดสินใจซื้อ และตัวคำนวณว่าถ้าลงเงิน"
            "เท่าที่พิมพ์ จะเสียหรือได้เท่าไรเมื่อโดน stop หรือถึงเป้า คำอย่าง R, P50 หรือ edge มีคำอธิบายในหัวข้อ "
            "'คำศัพท์' ที่แถบด้านข้าง",
        )),
        (tr("nav_core"), t(
            "Plans that hold for months and trade little. See what each plan holds now, split over your own amount, "
            "and how it did in the test. No ETF plan has made more than SPY so far; they mainly lose less in "
            "bad markets.",
            "แผนที่ถือเป็นเดือนและซื้อขายน้อย ดูได้ว่าแต่ละแผนถืออะไรอยู่ แบ่งตามจำนวนเงินของคุณ และผลทดสอบย้อนหลัง "
            "ตอนนี้ยังไม่มีแผน ETF ไหนได้เงินมากกว่า SPY จุดเด่นคือขาดทุนน้อยลงตอนตลาดแย่",
        )),
        (tr("nav_council"), t(
            "Run the AI council on up to 5 stocks with your key, then see what to do and why: each persona's vote, "
            "the headlines it read and a summary. Below that are the official daily council results that are scored.",
            "สั่ง AI council วิเคราะห์หุ้นได้ครั้งละไม่เกิน 5 ตัวด้วย key ของคุณ แล้วดูว่าควรทำอะไรและเพราะอะไร: "
            "โหวตของแต่ละบทบาท ข่าวที่อ่าน และบทสรุป ด้านล่างคือผล council รอบรายวันที่ถูกนับคะแนน",
        )),
        (tr("nav_quant"), t(
            "No AI and no news: 4 rule-based strategies tested on 2 years of prices. The number is how much of the "
            "stock the best strategy holds today. Stocks the daily run does not cover are computed on the spot.",
            "ไม่ใช้ AI และไม่อ่านข่าว ใช้ 4 กลยุทธ์แบบสูตรที่ทดสอบกับราคาย้อนหลัง 2 ปี ตัวเลขคือกลยุทธ์ที่ดีที่สุด"
            "ถือหุ้นตัวนั้นอยู่เท่าไรวันนี้ หุ้นที่ระบบรายวันไม่ได้รันจะคำนวณสดให้",
        )),
        (tr("nav_lab"), t(
            "Two simple rules being tested since 1 Dec 2026: Reversal (a big move vs SPY fades) and News split "
            "(same, but follows the move when there was news). Shows each day's moves, news counts and the two "
            "probabilities. Research only, no BUY / SELL.",
            "กฎง่ายๆ 2 ตัวที่เริ่มทดลองตั้งแต่ 1 ธ.ค. 2026: Reversal (หุ้นที่ขยับแรงกว่า SPY มักกลับตัว) และ News split "
            "(แบบเดียวกัน แต่ถ้ามีข่าวจะเดาว่าไปต่อ) แสดงการขยับของแต่ละวัน จำนวนข่าว และความน่าจะเป็นของทั้งสองกฎ "
            "เป็นงานวิจัยเท่านั้น ไม่มีคำแนะนำซื้อ/ขาย",
        )),
        (tr("nav_history"), t(
            "Run history: every run you started here, with the votes and a JSON download. Scores: whether the "
            "council, Quant and the rules on trial beat simple baselines, each number with its 95% range.",
            "ประวัติการรัน: ทุกครั้งที่คุณสั่งรันจากเว็บนี้ พร้อมโหวตและไฟล์ JSON ให้ดาวน์โหลด "
            "คะแนน: council, Quant และกลยุทธ์ทดลอง ชนะวิธีง่ายๆ หรือยัง ทุกตัวเลขมีช่วงความเชื่อมั่น 95% กำกับ",
        )),
        (tr("nav_setup"), t(
            "Where to get an API key for each AI provider and how to set keys for the daily run.",
            "วิธีขอ API key ของแต่ละเจ้า และวิธีตั้ง key ให้ตัวรันรายวัน",
        )),
    ]
    st.markdown("\n".join(f"- **{name}**: {desc}" for name, desc in pages))

with st.container(key="sheet_guide_read"):
    theme.sheet_head(t("How to read the results", "อ่านผลยังไง"))
    st.markdown(t(
        "- **Probability (0 to 1)**: the chance the stock closes higher. Above 0.50 points up, below points down.\n"
        "- **BUY**: 0.58 or more, and the council agrees. **SELL**: 0.42 or less. **HOLD**: in between.\n"
        "- **WAIT**: the council is unsure (average confidence under 0.5) or split (fewer than 60% agree).\n"
        "- **Quant**: 0.25 = the strategy holds none of the stock, 0.50 = half, 0.75 = fully invested. "
        "It never goes beyond 0.25 or 0.75, so 0.25 means *not holding*, not a strong sell.\n"
        "- **Scored / not scored**: only the daily run counts toward the score. Runs you start here are kept "
        "in History but are not scored.\n"
        "- **How a prediction is checked**: 5 trading days later, from the next day's open (a signal comes after the "
        "close, so nobody could buy at that close) to the close on day 5.\n"
        "- **Numbers in [ ] on Scores**: the 95% range. A ✓ needs the whole range to clear the bar, so a lucky "
        "average is not enough. Expect this to take months.\n"
        "- **vs SPY**: did the stock beat the market over those 5 days. Big stocks mostly move with the market, "
        "so this is the real test of picking stocks.",
        "- **ความน่าจะเป็น (0 ถึง 1)**: โอกาสที่หุ้นจะปิดสูงขึ้น เกิน 0.50 คือชี้ขึ้น ต่ำกว่าคือชี้ลง\n"
        "- **ซื้อ (BUY)**: 0.58 ขึ้นไป และ council เห็นตรงกัน **ขาย (SELL)**: 0.42 ลงมา **ถือ (HOLD)**: อยู่ระหว่างนั้น\n"
        "- **รอดูก่อน (WAIT)**: council ไม่มั่นใจ (ความมั่นใจเฉลี่ยต่ำกว่า 0.5) หรือเสียงแตก (เห็นตรงกันไม่ถึง 60%)\n"
        "- **Quant**: 0.25 = กลยุทธ์ไม่ถือหุ้นตัวนี้ 0.50 = ถือครึ่งหนึ่ง 0.75 = ถือเต็ม "
        "ไม่มีค่าต่ำกว่า 0.25 หรือสูงกว่า 0.75 ดังนั้น 0.25 แปลว่า *ไม่ถือ* ไม่ได้แปลว่าให้ขายแรงๆ\n"
        "- **นับคะแนน / ไม่นับคะแนน**: นับเฉพาะรอบรายวันของระบบ ผลที่คุณสั่งรันเองเก็บไว้ในหน้าประวัติ แต่ไม่นับคะแนน\n"
        "- **ตรวจผลยังไง**: อีก 5 วันทำการ วัดจากราคาเปิดของวันถัดไป (สัญญาณออกหลังตลาดปิด ซื้อที่ราคาปิดไม่ทัน) "
        "ถึงราคาปิดวันที่ 5\n"
        "- **ตัวเลขใน [ ] หน้าคะแนน**: ช่วงความเชื่อมั่น 95% จะได้ ✓ ต้องผ่านเกณฑ์ทั้งช่วง ค่าเฉลี่ยที่ฟลุคผ่านไม่พอ "
        "จึงน่าจะใช้เวลาหลายเดือน\n"
        "- **vs SPY**: หุ้นชนะตลาดใน 5 วันนั้นหรือไม่ หุ้นใหญ่ส่วนมากขยับตามตลาด ตัวนี้จึงวัดฝีมือเลือกหุ้นจริงๆ",
    ))

with st.container(key="sheet_guide_tips"):
    theme.sheet_head(t("Tips and limits", "เคล็ดลับและข้อจำกัด"))
    st.markdown(t(
        "- **Dark mode and language** are the switches pinned at the top of every page. In Thai, the council's "
        "reasons, summary and headlines are translated by the AI whose key is in the sidebar (once per text in your session; "
        "without a key they stay in English).\n"
        "- **Filters** (date range, stocks, sources) are in the sidebar on Today, Council and Quant.\n"
        "- To **see everything** the daily run covers, clear *My stocks* on Today.\n"
        "- Up to **5 stocks per run**. Each AI run uses your provider's tokens; Gemini has a free tier.\n"
        "- Runs started here are kept until the app restarts. Download the JSON from History to keep one.\n"
        "- The daily run happens after each US trading day, around 04:30 Thai time.\n"
        "- This is an experiment. Nothing here is investment advice.",
        "- **โหมดมืดและภาษา** เป็นปุ่มที่ปักไว้ด้านบนของทุกหน้า เมื่อเลือกภาษาไทย เหตุผล บทสรุป และหัวข้อข่าวของ council "
        "จะถูกแปลเป็นไทยโดย AI ตาม key ที่ใส่ไว้ที่แถบซ้าย (แปลครั้งเดียวต่อข้อความใน session ของคุณ ถ้าไม่มี key จะแสดงเป็นภาษาอังกฤษ)\n"
        "- **ตัวกรอง** (ช่วงวันที่ หุ้น แหล่งสัญญาณ) อยู่ที่แถบซ้ายในหน้า วันนี้ Council และ Quant\n"
        "- ถ้าอยาก **ดูทุกหุ้น** ที่ระบบรันรายวัน ให้ลบหุ้นในช่อง *หุ้นที่ฉันสนใจ* ที่หน้าวันนี้ออกให้หมด\n"
        "- รันได้ **ครั้งละไม่เกิน 5 ตัว** ทุกครั้งที่ให้ AI วิเคราะห์จะใช้ token ของเจ้าที่คุณใส่ key (Gemini มีแบบฟรี)\n"
        "- ผลที่รันจากเว็บนี้เก็บไว้จนกว่าแอปจะรีสตาร์ต ถ้าอยากเก็บไว้ ให้ดาวน์โหลด JSON จากหน้าประวัติ\n"
        "- ระบบรันรายวันหลังตลาดสหรัฐปิด ทุกวันทำการ ประมาณ 04:30 น. เวลาไทย\n"
        "- นี่คือการทดลอง ไม่มีส่วนไหนเป็นคำแนะนำการลงทุน",
    ))
