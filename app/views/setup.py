"""Setup guide: how to connect LLM API keys and trading accounts. Shows only whether a key is set."""

from __future__ import annotations

import streamlit as st

from app import theme
from app.i18n import lang, tr
from app.keys import KEYS, is_set


def _secrets() -> dict:
    try:
        return dict(st.secrets)
    except Exception:  # no secrets.toml
        return {}


def t(en: str, th: str) -> str:
    return th if lang() == "th" else en


st.title(tr("setup_title"))
st.caption(t(
    "Reading the dashboard needs no keys. To run the council from the dashboard, type a key in the sidebar under API key (kept in your browser session only). The daily runner on GitHub Actions needs GEMINI_API_KEY as a repo secret. This page never shows a key's value, only whether it is set where this app runs.",
    "ดู dashboard ไม่ต้องใช้ key ถ้าจะรัน council จาก dashboard ให้ใส่ key ที่แถบซ้ายในหัวข้อ API key (เก็บแค่ใน session ของเบราว์เซอร์) "
    "ตัวรันรายวันบน GitHub Actions ต้องใช้ GEMINI_API_KEY เป็น secret ของ repo "
    "หน้านี้ไม่แสดงค่า key แสดงแค่ว่าตั้งไว้แล้วหรือยังบนเครื่องที่รันแอปนี้",
))

# ---- status -------------------------------------------------------------------------
st.subheader(tr("setup_status"))
sec = _secrets()
rows = []
for k in KEYS:
    ok = is_set(k.name, sec)
    rows.append({
        t("Variable", "ตัวแปร"): k.name,
        t("Service", "บริการ"): k.service,
        t("Used by", "ใช้ที่"): k.used_by,
        t("Status", "สถานะ"): ("✅ " + t("set", "ตั้งแล้ว")) if ok else
                              ("⚠️ " + t("missing (required)", "ยังไม่ตั้ง (จำเป็น)") if k.required
                               else "○ " + t("not set", "ยังไม่ตั้ง")),
        t("Get it", "ขอได้ที่"): k.get_url,
    })
st.dataframe(rows, hide_index=True, use_container_width=True,
             column_config={t("Get it", "ขอได้ที่"): st.column_config.LinkColumn()})

# ---- where to put keys ------------------------------------------------------------------
st.subheader(t("Where to put the keys", "ใส่ key ไว้ที่ไหน"))
tab_local, tab_gh, tab_cloud = st.tabs([t("On your computer (.env)", "บนเครื่อง (.env)"),
                                        "GitHub Actions", "Streamlit Cloud"])
with tab_local:
    st.markdown(t(
        "1. In the repo folder, create a file named `.env` (it is already in `.gitignore`, so git will not commit it).\n"
        "2. Add one line per key, then restart the runner or `streamlit run app/main.py`.",
        "1. ในโฟลเดอร์ repo สร้างไฟล์ชื่อ `.env` (ไฟล์นี้อยู่ใน `.gitignore` แล้ว git จะไม่ commit ขึ้นไป)\n"
        "2. ใส่ key บรรทัดละตัว แล้วรันตัวรันหรือ `streamlit run app/main.py` ใหม่",
    ))
    st.code(
        "# LLM (council)\nGEMINI_API_KEY=your-gemini-key\n# OPENAI_API_KEY=\n# ANTHROPIC_API_KEY=\n"
        "# DEFAULT_PROVIDER=gemini\n",
        language="bash",
    )
with tab_gh:
    st.markdown(t(
        "The daily runner runs on GitHub Actions, so it reads keys from the repo's secrets.\n\n"
        "1. Open [Settings → Secrets and variables → Actions]"
        "(https://github.com/daniel01-bit/trading-sim/settings/secrets/actions) of `trading-sim`.\n"
        "2. Click **New repository secret**, name it exactly as in the table (e.g. `GEMINI_API_KEY`), paste the value, save.\n"
        "3. The next scheduled run picks it up. To test now: **Actions** tab → the workflow → **Run workflow**.",
        "ตัวรันรายวันรันบน GitHub Actions จึงอ่าน key จาก secret ของ repo\n\n"
        "1. เปิด [Settings → Secrets and variables → Actions]"
        "(https://github.com/daniel01-bit/trading-sim/settings/secrets/actions) ของ `trading-sim`\n"
        "2. กด **New repository secret** ตั้งชื่อให้ตรงกับตาราง (เช่น `GEMINI_API_KEY`) วางค่า แล้วกดบันทึก\n"
        "3. รอบถัดไปจะใช้ key นี้เอง ถ้าอยากลองทันที ไปที่แท็บ **Actions** → เลือก workflow → **Run workflow**",
    ))
with tab_cloud:
    st.markdown(t(
        "Usually skip this: on the public app each visitor types their own key on the Run council page. A key saved here is used by Run council only if you also set `TRADING_SIM_ALLOW_SERVER_KEY = \"1\"`, and then anyone who opens the app can spend your quota.\n\n"
        "On [share.streamlit.io](https://share.streamlit.io): your app → **⋮ → Settings → Secrets**, then paste TOML:",
        "ปกติข้ามข้อนี้ได้ บนแอปสาธารณะ ผู้ใช้แต่ละคนใส่ key ของตัวเองที่หน้า รัน Council ได้เลย key ที่ใส่ตรงนี้จะถูกใช้ในหน้า รัน Council ก็ต่อเมื่อตั้ง `TRADING_SIM_ALLOW_SERVER_KEY = \"1\"` ด้วย ซึ่งจะทำให้ใครก็ตามที่เปิดแอปใช้โควตาของคุณได้\n\n"
        "ที่ [share.streamlit.io](https://share.streamlit.io): เลือกแอป → **⋮ → Settings → Secrets** แล้ววางแบบ TOML:",
    ))
    st.code('GEMINI_API_KEY = "your-gemini-key"', language="toml")

# ---- per-service steps ------------------------------------------------------------------
st.subheader(t("Getting each key", "วิธีขอ key แต่ละเจ้า"))
with st.expander("Google Gemini  ·  GEMINI_API_KEY  " + t("(recommended, has a free tier)", "(แนะนำ มีโควตาฟรี)"),
                 expanded=True):
    st.markdown(t(
        "1. Sign in at [Google AI Studio](https://aistudio.google.com/apikey).\n"
        "2. **Create API key** → pick or create a Google Cloud project → copy the key.\n"
        "3. Put it in `GEMINI_API_KEY`. The council uses 6–10 calls per ticker per day, so start with ~5 tickers "
        "to stay inside the free quota.",
        "1. เข้าสู่ระบบที่ [Google AI Studio](https://aistudio.google.com/apikey)\n"
        "2. กด **Create API key** → เลือกหรือสร้าง Google Cloud project → คัดลอก key\n"
        "3. ใส่ใน `GEMINI_API_KEY` council ใช้ประมาณ 6–10 calls ต่อหุ้นต่อวัน เริ่มที่ราว 5 หุ้นจะอยู่ในโควตาฟรี",
    ))
with st.expander("OpenAI  ·  OPENAI_API_KEY"):
    st.markdown(t(
        "1. [platform.openai.com/api-keys](https://platform.openai.com/api-keys) → **Create new secret key**.\n"
        "2. Add billing credit first; keys without credit fail.\n"
        "3. Set `OPENAI_API_KEY`, and `DEFAULT_PROVIDER=openai` if you want it as the main model.",
        "1. ไปที่ [platform.openai.com/api-keys](https://platform.openai.com/api-keys) → **Create new secret key**\n"
        "2. ต้องเติมเครดิตก่อน ไม่งั้น key จะใช้ไม่ได้\n"
        "3. ตั้ง `OPENAI_API_KEY` และ `DEFAULT_PROVIDER=openai` ถ้าจะใช้เป็นโมเดลหลัก",
    ))
with st.expander("Anthropic Claude  ·  ANTHROPIC_API_KEY"):
    st.markdown(t(
        "1. [console.anthropic.com](https://console.anthropic.com/settings/keys) → **Create Key**.\n"
        "2. Add credit under Billing.\n3. Set `ANTHROPIC_API_KEY` (and `DEFAULT_PROVIDER=anthropic` to make it the main model).",
        "1. ไปที่ [console.anthropic.com](https://console.anthropic.com/settings/keys) → **Create Key**\n"
        "2. เติมเครดิตที่หน้า Billing\n3. ตั้ง `ANTHROPIC_API_KEY` (และ `DEFAULT_PROVIDER=anthropic` ถ้าจะใช้เป็นโมเดลหลัก)",
    ))
with st.expander("Ollama  ·  OLLAMA_BASE_URL  " + t("(free, runs on your computer)", "(ฟรี รันบนเครื่องคุณ)")):
    st.markdown(t(
        "1. Install [Ollama](https://ollama.com/download), then run `ollama pull <model>`.\n"
        "2. Default URL is `http://localhost:11434`. It works only when the runner is on the same computer, "
        "not on GitHub Actions.",
        "1. ติดตั้ง [Ollama](https://ollama.com/download) แล้วรัน `ollama pull <ชื่อโมเดล>`\n"
        "2. URL เริ่มต้นคือ `http://localhost:11434` ใช้ได้เฉพาะเมื่อตัวรันอยู่บนเครื่องเดียวกัน ใช้บน GitHub Actions ไม่ได้",
    ))

st.markdown(f"### {t('Trading accounts', 'กระดานเทรด')} &nbsp; {theme.pill(t('not connected yet', 'ยังไม่เชื่อม'), 'warn')}",
            unsafe_allow_html=True)
st.info(t(
    "trading-sim trades only on the built-in Local Paper broker, which needs no keys. By plan, Alpaca and Binance "
    "are connected only after the Scoreboard shows an edge, so trading-sim does not read any broker key yet. "
    "The steps below prepare paper / testnet accounts; keep the keys somewhere safe (a password manager) until then.",
    "ตอนนี้ trading-sim เทรดด้วย Local Paper ในตัวเท่านั้น ซึ่งไม่ต้องใช้ key ตามแผน Alpaca และ Binance จะเชื่อมหลัง "
    "Scoreboard แสดงว่ามี edge แล้ว จึงยังไม่มีส่วนไหนอ่าน key ของกระดานเทรด ขั้นตอนด้านล่างใช้เตรียมบัญชี paper / testnet "
    "ไว้ก่อน เก็บ key ไว้ในที่ปลอดภัย (เช่น password manager) จนกว่าจะเชื่อมจริง",
))
with st.expander("Alpaca (US stocks)"):
    st.markdown(t(
        "1. Sign up at [alpaca.markets](https://app.alpaca.markets). Paper trading is free and needs no deposit.\n"
        "2. Switch to the **Paper** account (top left) → **API Keys** on the right → **Generate New Keys**.\n"
        "3. Copy both the Key ID and the Secret (the secret is shown once) and store them safely.\n"
        "4. Paper keys talk to `paper-api.alpaca.markets`; live keys are separate and come later.",
        "1. สมัครที่ [alpaca.markets](https://app.alpaca.markets) บัญชี paper ใช้ฟรี ไม่ต้องฝากเงิน\n"
        "2. สลับไปบัญชี **Paper** (มุมซ้ายบน) → **API Keys** ด้านขวา → **Generate New Keys**\n"
        "3. คัดลอกทั้ง Key ID และ Secret (Secret จะแสดงครั้งเดียว) แล้วเก็บไว้ในที่ปลอดภัย\n"
        "4. key ของ paper ใช้กับ `paper-api.alpaca.markets` ส่วน key บัญชีจริงแยกกัน ไว้ทำทีหลัง",
    ))
with st.expander("Binance (crypto)"):
    st.markdown(t(
        "1. For testing, log in at [testnet.binance.vision](https://testnet.binance.vision/) with GitHub → "
        "**Generate HMAC_SHA256 Key**. Testnet money is fake.\n"
        "2. Store the API key and secret safely.\n"
        "3. For a real account later: Binance → **API Management** → create key, enable **Spot trading only**, "
        "never enable withdrawals, and restrict it to trusted IPs.",
        "1. สำหรับทดสอบ เข้าสู่ระบบที่ [testnet.binance.vision](https://testnet.binance.vision/) ด้วย GitHub → "
        "**Generate HMAC_SHA256 Key** เงินใน testnet เป็นเงินปลอม\n"
        "2. เก็บ API key และ secret ไว้ในที่ปลอดภัย\n"
        "3. ถ้าจะใช้บัญชีจริงทีหลัง: Binance → **API Management** → สร้าง key เปิดแค่ **Spot trading** "
        "ห้ามเปิดสิทธิ์ถอนเงิน และจำกัด IP ที่ใช้ได้",
    ))

st.subheader(t("Safety rules", "กฎความปลอดภัย"))
st.markdown(t(
    "- Never paste a key into code, an issue, a chat or a screenshot; only into `.env`, a secrets page or the Run council page.\n"
    "- Start every broker in paper / testnet mode. Switch to live only after the Scoreboard shows an edge.\n"
    "- If a key leaks, delete it at the provider right away and create a new one.\n"
    "- Give trading keys the smallest permissions: no withdrawals, IP-restricted.",
    "- ห้ามวาง key ในโค้ด, issue, แชต หรือภาพหน้าจอ ใส่ได้แค่ใน `.env` หน้า secrets หรือหน้า รัน Council\n"
    "- เริ่มทุกกระดานด้วยโหมด paper / testnet และเปลี่ยนเป็นเงินจริงหลัง Scoreboard แสดงว่ามี edge แล้วเท่านั้น\n"
    "- ถ้า key หลุด ให้ลบที่ผู้ให้บริการทันทีแล้วสร้างใหม่\n"
    "- ให้สิทธิ์ key เทรดน้อยที่สุด: ห้ามถอนเงิน และจำกัด IP",
))
