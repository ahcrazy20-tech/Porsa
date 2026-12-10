# Porsa: محلل أسهم البورصة المصرية

برنامج بيحلل أسهم البورصة المصرية (EGX) كل يوم بعد الإقفال، وبيطلّع احتمالات للمضاربة القصيرة. ده مش وعد بأرباح.

**المرحلة الحالية: 2.** المؤشرات الفنية ونظام الـ score. (المرحلة 1: سحب الأسعار وتخزينها وتحديثها كل يوم، خلصت.)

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
│   └── cli.py                 # commands you run
├── tests/                     # tests with fake data (no internet)
├── reports/
│   └── latest_scores.csv      # result of the last `analyze` (opens as a table on GitHub)
├── data/
│   ├── porsa.db               # the database (created on first run)
│   └── symbols.csv            # saved list of EGX stocks
└── requirements.txt
```

## التشغيل من الموبايل (من غير كمبيوتر)

البرنامج بيشتغل على سيرفرات GitHub، وإنت بتدوس الزرار من الموبايل بس.

1. افتح https://github.com/ahcrazy20-tech/Porsa/actions/workflows/data-manual.yml من المتصفح، أو افتح الريبو من تطبيق GitHub وادخل على **Actions**.
2. اختار **EGX data (manual)** ← اضغط **Run workflow**.
3. من خانة **command** اختار الأمر اللي عايزه، وفي خانة **symbols** اكتب أسهم معيّنة (زي `COMI ETEL`)، أو سيبها فاضية عشان يشتغل على كل الأسهم.
4. اضغط **Run workflow** الأخضر. بعد ما يخلص، افتح الـ run وانزل تحت هتلاقي النتيجة في **Summary**.
5. لو الأمر سحب بيانات، الداتابيز الجديدة بتتحفظ في الريبو لوحدها.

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
   المفروض تشوف `26 passed`.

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

كل الأرقام دي موجودة في `config.py` وتقدر تغيّرها. **ودي أوزان لسه متجرّبتش**: الـ backtest في المرحلة 3 هو اللي هيقول هي بتكسب ولا لأ.

## تحذيرات بصراحة

- **tvdatafeed مكتبة مش رسمية.** ممكن تبطّل تشتغل فجأة لو TradingView غيّر حاجة. عشان كده كل الكود الخاص بيها موجود في ملف واحد بس (`providers/tradingview.py`)، والنقل لـ EODHD معناه إننا نكتب provider جديد بس.
- **تعديل الأسهم المجانية في البورصة المصرية مش مضمون على TradingView.** أول سحب كامل طلّع 57 قفزة مشبوهة في أسهم سايلة، عشان كده عملنا فحص `price_jump`. ومنحة صغيرة (زي سهم مجاني لكل 4، يعني نزول 20%) مش هتبان في الفحص ده خالص.
- **التاريخ بيبدأ من 2015** (تقدر تغيّره من `HISTORY_START` في `config.py`) عشان الداتابيز تفضل صغيرة كفاية إنها تتحط في git.
