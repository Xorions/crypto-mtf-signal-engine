# BOT-Sinyal-Trading

Bot Telegram **Day Trading Lanjutan** yang mengirim sinyal trading crypto berdasarkan analisis **Multi-Timeframe (MTF)** dari data CoinGecko. Produk ini hanya menyediakan sinyal dan chart; tidak mengeksekusi order.

## Fitur

- **Analisis Multi-Timeframe**: HTF 4H/1D menentukan **Trend Bias**, LTF 1H/15M menentukan **Entry, SL, TP**.
- **Konfluensi indikator**:
  - Utama: Support/Resistance, Supply/Demand, SMC (BOS/CHoCH), Order Block (bullish/bearish).
  - Pendukung: MACD crossover, RSI divergence, deteksi Volume/Whale Spike.
- **Confluence Checklist** di setiap sinyal: SMC/OB, S&D/S&R, MACD/RSI, Whale/Vol.
- **Evaluasi sinyal sesi sebelumnya** di bagian atas pesan (HIT TP1/TP2/SL, FLOATING) — Sesi Malam mengevaluasi Sesi Pagi, Sesi Pagi mengevaluasi Sesi Malam.
- **Pencatatan hasil & win-rate mingguan**: hasil evaluasi (TP1/TP2/SL) tersimpan permanen di history dan dirangkum sebagai statistik 7 hari terakhir.
- **SL/TP berbasis ATR** (default SL 2× ATR, TP1 2×, TP2 3×).
- **Gambar chart TradingView di notifikasi (opsional)**: sinyal BUY/SELL terbaik dilengkapi screenshot chart dengan level Entry, SL, TP1, TP2 tergambar jelas (via [CHART-IMG API](https://chart-img.com)). Tanpa API key, bot tetap mengirim teks biasa.
- **Filter kalender berita USD**: jeda scan di sekitar rilis berdampak tinggi dan cache feed lokal.

## Cara Kerja

Setiap sesi (10:00 & 16:00 WIB), GitHub Actions menjalankan `bot.py`:
1. Satu panggilan CoinGecko mengambil **Top 250 koin** (market cap) + sparkline 7 hari — stablecoin disaring.
2. **Quick scan** semua koin → shortlist kandidat momentum terkuat (`MTF_SCAN_LIMIT`, default 6).
3. **Deep scan MTF** per kandidat: chart 30 hari (1H/4H/1D) + 2 hari (15M). Hitung konfluensi SMC/OB, S&D/S&R, MACD/RSI, Whale/Volume.
4. **Evaluasi sesi sebelumnya**: membaca `data/history.json` (per kunci tanggal+sesi), membandingkan Entry/SL/TP dengan harga terkini → hasil HIT TP1/TP2/SL atau FLOATING, ditampilkan paling atas. Hasil **disimpan kembali** ke history (hasil final terkunci; sinyal masih mengambang dievaluasi ulang tiap sesi sampai tuntas/maks 3 hari), lalu dirangkum sebagai **win-rate 7 hari terakhir** di bawah blok evaluasi.
5. Pilih **TOP 5 sinyal terbaik** (BUY/LONG & SELL/SHORT paling solid), kirim ke Telegram (lampirkan gambar chart TradingView dengan level Entry/SL/TP bila `CHART_IMG_API_KEY` diisi), simpan sinyal sesi ini ke history (di-commit kembali agar terseusur antar sesi).

## Setup

1. Buat bot di [@BotFather](https://t.me/BotFather) → salin token.
2. Cek chat ID kamu di [@userinfobot](https://t.me/userinfobot).
3. Salin `.env.example` menjadi `.env` dan isi:
   ```
   TELEGRAM_BOT_TOKEN=<token bot>
   TELEGRAM_CHAT_ID=<id chat kamu>
   EVALUATION_CHAT_ID=<id grup evaluasi; opsional, default ke TELEGRAM_CHAT_ID>
   ```
4. **(Opsional) Gambar chart di notifikasi** — daftar gratis di [chart-img.com](https://chart-img.com), salin API key, lalu isi di `.env`:
   ```
   CHART_IMG_API_KEY=<api key chart-img>
   ```
   Plan gratis cukup untuk 2 sesi × 5 sinyal per hari (limit 50 gambar/hari). Tanpa key, notifikasi tetap terkirim sebagai teks biasa.
5. Jalankan satu siklus atau mode 24/7 M15 dengan Python 3.12:
   ```powershell
   & 'C:\Users\HP\AppData\Local\Programs\Python\Python312\python.exe' bot.py
   & 'C:\Users\HP\AppData\Local\Programs\Python\Python312\python.exe' bot.py --loop
   ```
6. Push ke GitHub, lalu tambahkan **repository secrets**:
   - `TELEGRAM_BOT_TOKEN`
   - `TELEGRAM_CHAT_ID`
   - Opsional: `CHART_IMG_API_KEY` (gambar chart), `COINGECKO_API_KEY`.
   - Opsional: `vars` `MTF_SCAN_LIMIT`, `CONFLUENCE_MIN`.

## Konfigurasi

| Variabel | Default | Keterangan |
|---|---|---|
| `TOP_COINS` | 250 | Jumlah koin dipindai |
| `TOP_SIGNALS` | 5 | Jumlah sinyal dikirim |
| `MTF_SCAN_LIMIT` | 6 | Kandidat deep-scan MTF |
| `CONFLUENCE_MIN` | 2 | Minimal kategori Confluence untuk BUY/SELL |
| `ATR_SL_MULT` | 2.0 | SL = ATR × pengali |
| `ATR_TP1_MULT` | 2.0 | TP1 = ATR × pengali |
| `ATR_TP2_MULT` | 3.0 | TP2 = ATR × pengali |
| `WHALE_VOLUME_MULT` | 2.5 | Ambang deteksi Whale Spike volume |
| `EVALUATION_MAX_AGE_DAYS` | 3 | Usia maksimal (hari) sinyal mengambang terus dievaluasi ulang |
| `WINRATE_WINDOW_DAYS` | 7 | Jendela hari ringkasan win-rate mingguan |
| `SIGNAL_COOLDOWN_HOURS` | 4 | Jeda kirim ulang per koin dan arah sinyal |
| `RRR_MIN` | 1.2 | Rasio risiko/target minimal TP1 |
| `RRR_TP2` | 2.2 | Rasio risiko/target TP2 |
| `EVALUATION_CHAT_ID` | `TELEGRAM_CHAT_ID` | Grup tujuan rekap harian pukul 07:00 WIB |
| `CHART_IMG_API_KEY` | kosong | API key CHART-IMG untuk gambar chart TradingView di notifikasi (opsional) |
| `BUY_THRESHOLD` | 3.0 | Skor minimum untuk BUY |
| `SELL_THRESHOLD` | -3.0 | Skor minimum untuk SELL |

## Struktur

```
bot.py                        # Entry point: quick scan → deep MTF scan → evaluasi → kirim
config.py                     # Konfigurasi & kredensial dari .env
telegram_sender.py            # Kirim pesan/foto ke Telegram
execution/chart_visualizer.py # Visualisasi chart TradingView (CHART-IMG API): URL gambar + level Entry/SL/TP
data/market.py                # CoinGecko (top coins, sparkline 7d, market_chart OHLC MTF)
data/history.py               # Simpan & evaluasi performa sinyal per sesi
data/history.json             # History sinyal yang dikirim (di-commit tiap sesi)
signals/indicators.py         # RSI, SMA, EMA, MACD, ATR, BOS/CHoCH, OB, S/R, S&D, RSI div, Whale
signals/engine.py             # Skoring MTF + Confluence Checklist → format pesan
data/news_filter.py           # Blackout kalender berita berdampak tinggi USD
tests/                        # Tes unit (unittest, tanpa network)
.github/workflows/daily.yml   # Scheduler 2x sehari (10:00 & 16:00 WIB)
```

## Disclaimer

Sinyal berbasis indikator otomatis & data publik — bukan saran finansial. Selalu lakukan riset sendiri (DYOR).
