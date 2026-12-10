# Porsa: محلل أسهم البورصة المصرية

برنامج بيحلل أسهم البورصة المصرية (EGX) كل يوم بعد الإقفال، وبيطلّع احتمالات للمضاربة القصيرة. ده مش وعد بأرباح.

**المرحلة الحالية: 3ب.** تحسين الاستراتيجية. (المراحل 1 و 2 و 3 خلصت.) ملخص حالة المشروع في `PROJECT_STATUS.md`.

## هيكل الملفات

```
porsa/
├── porsa/
│   ├── config.py              # all settings (dates, limits, thresholds)
│   ├── providers/
│   │   ├── base.py            # DataProvider interface (swap source here)
│   │   └── tradingview.py     # tvdatafeed implementation
│   ├── storage.py             # SQLite tables + read/write
│   ├── pipeline.py            # full download + daily incremental update
│   ├── quality.py             # data quality checks + load_clean_prices
│   ├── indicators.py          # RSI, MACD, MAs, ATR, volume, support/resistance
│   ├── scoring.py             # score 0-100, target, stop, R:R, filters
│   ├── backtest.py            # phase 3: test the score on past data with real costs
│   ├── research/              # phase 3b: strategy research (panel, strategies, engine, runner)
│   └── cli.py                 # commands you run
├── tests/                     # tests with fake data (no internet)
├── reports/
│   ├── latest_scores.csv      # result of the last `analyze` (opens as a table on GitHub)
│   ├── backtest_summary.csv   # backtest results per group and period
│   ├── backtest_yearly.csv    # signals vs baseline, year by year
│   └── backtest_trades.csv    # every simulated signal trade
├── data/
│   ├── porsa.db               # the database (NOT in git: kept on the Release "data-latest")
│   ├── paper/portfolio.json   # phase 4: the paper portfolio (forward test)
│   └── symbols.csv            # saved list of EGX stocks
└── requirements.txt
```

## التشغيل من الموبايل (من غير كمبيوتر)

البرنامج بيشتغل على سيرفرات GitHub، وإنت بتدوس الزرار من الموبايل بس.

1. افتح https://github.com/ahcrazy20-tech/Porsa/actions/workflows/data-manual.yml من المتصفح، أو افتح الريبو من تطبيق GitHub وادخل على **Actions**.
2. اختار **EGX data (manual)** ← اضغط **Run workflow**.
3. من خانة **command** اختار الأمر اللي عايزه، وفي خانة **symbols** اكتب أسهم معيّنة (زي `COMI ETEL`)، أو سيبها فاضية عشان يشتغل على كل الأسهم.
4. اضغط **Run workflow** الأخضر. بعد ما يخلص، افتح الـ run وانزل تحت هتلاقي النتيجة في **Summary**.
5. لو الأمر سحب بيانات، الداتابيز الجديدة بتترفع لوحدها كملف على Release اسمه `data-latest` (مش جوه git، عشان الريبو ميكبرش).

## التثبيت على ويندوز (اختياري، لو عندك كمبيوتر)

1. **Python 3.11 أو أحدث**: نزّله من https://www.python.org/downloads/ ، وإنت بتثبّته **علّم على "Add python.exe to PATH"**.
2. **Git**: نزّله من https://git-scm.com/download/win وثبّته بالإعدادات الافتراضية.
3. افتح **PowerShell** وانسخ الريبو:
   ```powershell
   cd $HOME\Documents
   git clone https://github.com/ahcrazy20-tech/Porsa.git
   cd Porsa
   ```
4. اعمل بيئة افتراضية (virtual environment) عشان مكتبات المشروع متتلخبطش مع أي حاجة تانية:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
   لو ظهرلك خطأ فيه `running scripts is disabled`، شغّل الأمر ده مرة واحدة، وبعدها جرّب تاني:
   ```powershell
   Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
   ```
   هتعرف إن البيئة اشتغلت لما تلاقي `(.venv)` في أول السطر.
5. ثبّت المكتبات:
   ```powershell
   pip install -r requirements.txt
   ```
6. اتأكد إن كله تمام:
   ```powershell
   python -m pytest -q
   ```
   المفروض تشوف `36 passed`.

> كل مرة تفتح PowerShell جديد، ادخل على فولدر `Porsa` وشغّل `.\.venv\Scripts\Activate.ps1` الأول.

## التشغيل

**1) جرّب على سهمين الأول:**
```powershell
python -m porsa.cli backfill --symbols COMI ETEL
python -m porsa.cli status
```

**2) سحب التاريخ لكل الأسهم (مرة واحدة، وهياخد حوالي 10 لـ 20 دقيقة):**
```powershell
python -m porsa.cli backfill
```

**3) التحديث اليومي (بعد الساعة 3 العصر بتوقيت القاهرة):**
```powershell
python -m porsa.cli update
```

**أوامر تانية:**
| الأمر | بيعمل إيه |
|---|---|
| `python -m porsa.cli symbols` | بيحدّث قائمة الأسهم المسجلة |
| `python -m porsa.cli check` | تقرير جودة البيانات |
| `python -m porsa.cli status` | بيعرض اللي متخزن في الداتابيز |
| `python -m porsa.cli analyze` | بيحسب المؤشرات والـ score لكل الأسهم ويطلّع الترشيحات |
| `python -m porsa.cli backtest` | بيجرّب الـ score على التاريخ كله بالتكاليف الحقيقية (حوالي دقيقة) |
| `python -m porsa.cli benchmarks` | بيسحب تاريخ EGX30 و EGX70/100 EWI وسعر الدولار (للمقارنة) |
| `python -m porsa.cli research --stage dev` | بيشغّل كل تجارب المرحلة 3ب على 2015–2021 بس |
| `python -m porsa.cli research --stage holdout` | الاستراتيجيات المجمّدة على 2022+ ("الامتحان"، وكل مرة بتتسجل) |

لو عندك حساب TradingView، ممكن تضيف بياناته عشان الحدود تبقى أقل. البيانات دي بتتحط في متغيرات البيئة، **مش جوه الكود**:
```powershell
$env:TV_USERNAME="your_user"; $env:TV_PASSWORD="your_pass"
```

## التحديث اليومي بيشتغل إزاي

- بيجيب آخر 30 يوم لكل سهم، وبيقارنهم باللي متخزن عندنا.
- لو الأسعار القديمة اتغيرت (يعني TradingView عدّل السهم بعد أسهم مجانية أو تجزئة)، بيعيد سحب تاريخ السهم كله، عشان ميبقاش عندنا خليط من أسعار معدّلة وأسعار مش معدّلة.
- لو شغّلته قبل الإقفال، بيتجاهل شمعة النهارده لأنها لسه مش كاملة.
- لو سهم واحد فشل، الباقي بيكمل عادي، والفشل بيتسجل في جدول `fetch_log`.

## فحص جودة البيانات (`check`)

| المشكلة | معناها |
|---|---|
| `price_jump` | السهم اتحرك أكتر من 30% في يوم، وفضل عند السعر الجديد ده. **غالبًا أسهم مجانية أو تجزئة مش متعدّلة، أو بيانات غلط.** راجعه قبل ما تثق في تاريخ السهم |
| `price_spike` | حركة كبيرة بس السعر رجع تاني خلال كام يوم. غالبًا صفقة صغيرة أو تيك غلط |
| `illiquid` | متوسط التداول اليومي أقل من مليون جنيه. صعب تدخل وتخرج بالأسعار اللي ظاهرة |
| `bad_ohlc` | شمعة غلط، زي مثلًا الـ high يطلع أقل من الإقفال |
| `stale` | مفيش بيانات جديدة من أكتر من 10 أيام (السهم ممكن يكون موقوف أو اتشطب) |
| `short_history` | تاريخ السهم أقل من 120 يوم، وده ميكفيش للتحليل |

النتايج بتتحفظ في جدول `data_issues`. في المرحلة 2 هنستبعد الأسهم اللي عليها مشاكل من الترشيحات.

## التحليل والـ score (`analyze`)

من الموبايل: Actions ← **EGX data (manual)** ← Run workflow ← اختار `analyze`. النتيجة بتظهر في **Summary**، والجدول الكامل بيتحفظ في `reports/latest_scores.csv` (افتحه من الريبو وهيظهرلك كجدول).

التحليل بيستخدم بس الأسعار اللي بعد آخر قفزة مشبوهة في كل سهم (`load_clean_prices`).

**الـ score (من 0 لـ 100):**
| الجزء | النقط | بيقيس إيه |
|---|---|---|
| trend | 30 | السعر فوق متوسط 20 و 50، ومتوسط 50 طالع وفوق متوسط 200 |
| momentum | 20 | RSI ما بين 50 و 65 أحسن حاجة. فوق 70 دخول متأخر، وتحت 40 السهم ضعيف |
| macd | 20 | الـ histogram موجب وبيزيد، أو فيه تقاطع إيجابي جديد |
| volume | 15 | يوم طالع بحجم أعلى من المتوسط = شراء. ويوم نازل بحجم عالي = بيع (صفر) |
| setup | 15 | نسبة العائد للمخاطرة (R:R)، وفيه خصم لو السعر بعيد قوي عن متوسط 20 |

- **وقف الخسارة:** تحت أقرب دعم بنص ATR، بس مش أقرب من 1 ATR ولا أبعد من 3 ATR.
- **الهدف:** أقرب مقاومة، وأقصاه 4 ATR. ولو السهم عند قمة جديدة ومفيش مقاومة، بيبقى 3 ATR.
- **الترشيح:** `strong` لو الـ score من 70 وطالع، و `watch` لو من 55، **وبشرط إن R:R يبقى 1.5 أو أكتر**.
- **بيتستبعد من الترشيحات:** السهم اللي سيولته ضعيفة (أقل من مليون جنيه في اليوم، وتقدر تلغي الشرط ده من `EXCLUDE_ILLIQUID` في `config.py`)، والسهم اللي تاريخه النضيف أقل من 120 يوم، والسهم الموقوف.

كل الأرقام دي موجودة في `config.py` وتقدر تغيّرها. **الـ backtest (تحت) بيقول إن الترشيحات دي مش بتكسب بعد التكاليف لحد دلوقتي.**

## الـ Backtest (`backtest`)

من الموبايل: Actions ← **EGX data (manual)** ← Run workflow ← اختار `backtest` وسيب خانة symbols فاضية. النتيجة في **Summary**، والجداول بتتحفظ في `reports/`.

**القواعد:**
- كل يوم في التاريخ بيتحسبله الـ score بنفس كود `analyze` بالظبط (فيه test بيتأكد)، وبالبيانات اللي كانت متاحة لحد اليوم ده بس.
- الشراء على سعر **فتح اليوم اللي بعد الإشارة**. لو الفتح أصلًا فوق الهدف أو تحت الوقف، مفيش صفقة.
- الخروج: الهدف أو الوقف. لو الاتنين في نفس الشمعة، بنفترض الوقف. ولو فتح تحت الوقف، بنبيع على الفتح. ومن غير ده، بنخرج بعد 20 يوم تداول على الإقفال.
- **التكاليف (من صفحة رسوم ثاندر):** عمولة 0.1% + 2 جنيه، EGX 0.01%، MCDR 0.01%، FRA 0.005% (أقل حاجة 1 جنيه)، تأمين مخاطر 0.005%، دمغة 0.05%. ده على الشراء وعلى البيع.
- **الانزلاق:** 0.3% لكل ناحية لو السهم بيتداول بأكتر من 5 مليون في اليوم، و0.6% لو أقل.
- السيولة بتتقاس في يوم الإشارة، والسهم اللي تحت مليون جنيه في اليوم مبيتشريش.
- القفزات السعرية بتقسم تاريخ السهم لأجزاء، ومفيش صفقة بتعدّي قفزة.
- **baseline:** نفس القواعد على أي سهم في أي يوم. الجنيه اتعوّم أكتر من مرة، فلازم الإشارة تكسب الـ baseline، مش بس تكسب.
- **in-sample** لحد آخر 2021، و **out-of-sample** من 2022. أي تعديل في الأوزان بعد كده لازم يتعمل على الفترة الأولى بس.

**أول نتيجة (2026-12-10، 289 سهم، 2015–2026):**

| | صفقات | نسبة النجاح | متوسط الصفقة بعد التكاليف |
|---|---|---|---|
| baseline (أي سهم، R:R ≥ 1.5) | 40,511 | 38.7% | -0.58% |
| `watch` | 3,278 | 41.3% | -0.34% |
| `strong` | 5,111 | 39.8% | -0.11% |
| `strong` out-of-sample (2022+) | 3,543 | 39.9% | -0.10% |

- **الخلاصة: مفيش ميزة تكسب فلوس بعد التكاليف.** الـ score أحسن من العشوائي بحوالي 0.4% في الصفقة، وده ثابت في الفترتين، بس متوسط الربح قبل التكاليف حوالي 1% والتكاليف مع الانزلاق حوالي 1.25%.
- حساب فيه 5 صفقات في نفس الوقت كان هيخسر 85% في 11 سنة.
- نسبة النجاح بتظهر في عمود `hist_win_rate` في `latest_scores.csv`، و`hist_avg_ret` هو متوسط الصفقة.
- لو شغّلت `backtest` على أسهم معيّنة بس، الجداول بتتكتب بنتيجة الأسهم دي بس. شغّله على كل الأسهم.

## تحذيرات بصراحة

- **tvdatafeed مكتبة مش رسمية.** ممكن تبطّل تشتغل فجأة لو TradingView غيّر حاجة. عشان كده كل الكود الخاص بيها موجود في ملف واحد بس (`providers/tradingview.py`)، والنقل لـ EODHD معناه إننا نكتب provider جديد بس.
- **تعديل الأسهم المجانية في البورصة المصرية مش مضمون على TradingView.** أول سحب كامل طلّع 57 قفزة مشبوهة في أسهم سايلة، عشان كده عملنا فحص `price_jump`. ومنحة صغيرة (زي سهم مجاني لكل 4، يعني نزول 20%) مش هتبان في الفحص ده خالص.
- **الـ backtest فيه survivorship bias:** بيجرّب على الأسهم المدرجة النهارده بس. الأسهم اللي اتشطبت (وغالبًا كانت بتنزل) مش موجودة، فالنتايج الحقيقية أسوأ من كده.
- **التاريخ بيبدأ من 2015** (تقدر تغيّره من `HISTORY_START` في `config.py`) عشان الداتابيز تفضل صغيرة كفاية إنها تتحط في git.

## أبحاث الاستراتيجية (المرحلة 3ب)

من الموبايل: Actions ← **Strategy research (manual)** ← Run workflow:
- `dev`: كل التجارب على 2015–2021. تقدر تشغّله في أي وقت. النتيجة في `reports/research/dev_latest.csv`.
- `holdout`: الـ 3 استراتيجيات المجمّدة (`FINALISTS` في `porsa/research/experiments.py`) على 2022 لحد النهارده، مع اختبار الحظ. كل مرة بتشغّله بتتسجل في `holdout_log.csv`. **متعدّلش الاستراتيجيات بعد ما تشوف نتيجته**، وإلا الامتحان مش هيبقى ليه لازمة.

شرح النتيجة والقواعد في `PROJECT_STATUS.md`.

## التشغيل اليومي التلقائي + المحفظة الورقية (المرحلة 4)

- الـ workflow **Daily signals** (`.github/workflows/daily.yml`) بيشتغل لوحده من الأحد للخميس الساعة 13:30 UTC (يعني 3:30 العصر في الشتا و4:30 في الصيف بتوقيت القاهرة). GitHub ساعات بيتأخر نص ساعة لساعة.
- بيعمل: تحديث الأسعار ← تحديث EGX30 ← إشارات F5 ← يوم جديد في المحفظة الورقية ← تقرير تليجرام ← يحفظ `data/paper/portfolio.json` و `docs/data/latest.json` في الريبو.
- تقدر تشغّله بإيدك: Actions ← **Daily signals** ← Run workflow.
- المحفظة الورقية بتبدأ بـ 100,000 جنيه في أول تشغيل. عشان تبدأ من الأول: امسح `data/paper/portfolio.json`.
- لو الشغل فشل، بيبعتلك رسالة على تليجرام فيها لينك الـ run.

### تجهيز بوت تليجرام (مرة واحدة)
1. في تليجرام دوّر على **@BotFather** (عليه علامة زرقا) ← Start ← ابعت `/newbot` ← اكتب اسم ← اكتب username لازم يخلص بـ `bot`. هيبعتلك **token** شكله `123456:ABC...`. انسخه ومتبعتهوش لحد.
2. افتح البوت الجديد بتاعك (اللينك في رسالة BotFather) واضغط **Start**.
3. في GitHub من المتصفح: الريبو ← **Settings** ← **Secrets and variables** ← **Actions** ← **New repository secret**. الاسم `TELEGRAM_BOT_TOKEN` والقيمة الـ token.
4. Actions ← **EGX data (manual)** ← Run workflow ← command = `telegram-test`. افتح الـ run ← Summary: هتلاقي `chat id: 123456789`.
5. اعمل secret تاني اسمه `TELEGRAM_CHAT_ID` بالرقم ده.
6. شغّل `telegram-test` تاني: المفروض توصلك رسالة "البوت شغال".
