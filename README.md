<div align="center">
  <img src="assets/logo.jpg.jpeg" alt="Crypto MTF Signal Engine logo" width="220">
  <h1>Crypto MTF Signal Engine</h1>
  <p><strong>Pure Signal &amp; Chart Assistant for Telegram</strong></p>
  <p>Analisis multi-timeframe, level trading terstruktur, dan pemantauan performa sinyal.</p>

  <p>
    <img src="https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.12">
    <img src="https://img.shields.io/badge/Telegram-Signal%20Bot-26A5E4?style=for-the-badge&logo=telegram&logoColor=white" alt="Telegram signal bot">
    <img src="https://img.shields.io/badge/Trading-Pure%20Signals-14B8A6?style=for-the-badge&logo=bitcoin&logoColor=white" alt="Pure signals">
    <a href="https://github.com/Xorions/crypto-mtf-signal-engine/actions/workflows/daily.yml"><img src="https://github.com/Xorions/crypto-mtf-signal-engine/actions/workflows/daily.yml/badge.svg" alt="GitHub Actions status"></a>
  </p>
</div>

---

Bot Telegram untuk memindai pasar crypto dan menyajikan sinyal berbasis indikator teknikal. Engine menggabungkan momentum, konfluensi multi-timeframe, level Entry/Stop Loss/Take Profit, filter berita USD, dan cooldown persisten.

> **Pure signal:** bot hanya mengirim analisis dan chart. Bot tidak terhubung ke akun exchange untuk membuka atau menutup posisi.

## Fitur

- **Analisis MTF:** bias tren dari timeframe 4H/1D dan setup entry dari 1H/15M.
- **Konfluensi teknikal:** struktur pasar dan Order Block, Support/Resistance, Supply/Demand, MACD, RSI, serta volume.
- **Level trading terukur:** SL berbasis ATR dan target TP dengan rasio minimum TP1 1.2R serta TP2 2.2R.
- **Filter berita USD:** jeda pemindaian pada 45 menit sebelum dan sesudah rilis berdampak tinggi; feed kalender memakai cache lokal.
- **Cooldown persisten:** pasangan simbol dan arah sinyal tidak dikirim ulang selama 4 jam, termasuk setelah restart.
- **Chart TradingView:** chart sinyal BUY/SELL dapat dikirim melalui CHART-IMG API.
- **Evaluasi performa:** hasil TP/SL dan ringkasan win-rate disimpan di history; evaluasi publik dijadwalkan sekali sehari pukul 07:00 WIB.
- **Mode M15:** loop sinkron pada penutupan candle ditambah jeda 15 detik, dengan penanganan error per siklus.

## Alur Analisis

1. Mengambil daftar koin dan data momentum dari CoinGecko.
2. Membuat shortlist kandidat berdasarkan momentum, RSI, dan volume.
3. Menganalisis kandidat secara mendalam pada timeframe 1H/15M dan 4H/1D.
4. Menggabungkan skor dengan checklist konfluensi, lalu menentukan arah dan level sinyal.
5. Menerapkan blackout berita serta cooldown sebelum mengirim sinyal ke Telegram.
6. Menyimpan sinyal dan hasil evaluasinya agar performa dapat ditinjau dari waktu ke waktu.

## Mulai Cepat

### 1. Siapkan Telegram

Buat bot melalui [@BotFather](https://t.me/BotFather), lalu siapkan chat ID tujuan. Untuk evaluasi ke grup yang berbeda, tambahkan bot ke grup tersebut dan isi `EVALUATION_CHAT_ID`.

### 2. Pasang konfigurasi

Salin `.env.example` menjadi `.env`, lalu isi token dan tujuan Telegram:

```dotenv
TELEGRAM_BOT_TOKEN=<token dari BotFather>
TELEGRAM_CHAT_ID=<chat ID kanal sinyal>
EVALUATION_CHAT_ID=<chat ID grup evaluasi; opsional>
```

`EVALUATION_CHAT_ID` akan memakai `TELEGRAM_CHAT_ID` jika dikosongkan. `CHART_IMG_API_KEY` dan `COINGECKO_API_KEY` bersifat opsional.

### 3. Jalankan dengan Python 3.12

Satu kali pemindaian:

```powershell
& 'C:\Users\HP\AppData\Local\Programs\Python\Python312\python.exe' bot.py
```

Mode loop M15 di Windows:

```powershell
& 'C:\Users\HP\AppData\Local\Programs\Python\Python312\python.exe' bot.py --loop
```

Instal dependency proyek dengan interpreter yang sama:

```powershell
& 'C:\Users\HP\AppData\Local\Programs\Python\Python312\python.exe' -m pip install -r requirements.txt
```

Pada Linux/VPS/Termux, gunakan executable Python 3.12 yang terpasang di server, misalnya `python3.12 bot.py --loop`.

## Jadwal

- `--loop`: menjalankan scan pada menit `00`, `15`, `30`, dan `45`, tepat 15 detik setelah batas candle M15.
- Evaluasi dan rekap win-rate: dikirim satu kali per tanggal WIB setelah pukul 07:00 ke `EVALUATION_CHAT_ID`.
- GitHub Actions: workflow briefing terjadwal menjalankan satu siklus sesuai cron yang tertera di `.github/workflows/daily.yml`.

State cooldown, kalender, dan pengiriman evaluasi disimpan sebagai JSON lokal di folder `data/`.

## Konfigurasi Utama

| Variabel | Default | Keterangan |
|---|---:|---|
| `TOP_COINS` | `250` | Jumlah koin yang dipindai |
| `TOP_SIGNALS` | `5` | Maksimum sinyal yang ditampilkan |
| `MTF_SCAN_LIMIT` | `6` | Kandidat untuk deep scan MTF |
| `CONFLUENCE_MIN` | `2` | Minimum cek konfluensi untuk sinyal BUY/SELL |
| `ATR_SL_MULT` | `2.0` | Pengali ATR untuk jarak Stop Loss |
| `ATR_TP1_MULT` | `2.0` | Target ATR dasar TP1; juga dijaga minimal `RRR_MIN` |
| `ATR_TP2_MULT` | `3.0` | Target ATR dasar TP2; juga dijaga minimal `RRR_TP2` |
| `RRR_MIN` | `1.2` | Rasio minimum TP1 terhadap risiko SL |
| `RRR_TP2` | `2.2` | Rasio minimum TP2 terhadap risiko SL |
| `SIGNAL_COOLDOWN_HOURS` | `4` | Cooldown per kombinasi simbol dan arah |
| `EVALUATION_CHAT_ID` | `TELEGRAM_CHAT_ID` | Tujuan evaluasi harian pukul 07:00 WIB |
| `EVALUATION_MAX_AGE_DAYS` | `3` | Batas umur evaluasi sinyal floating |
| `WINRATE_WINDOW_DAYS` | `7` | Jendela statistik win-rate |
| `CHART_IMG_API_KEY` | kosong | API key chart opsional |
| `COINGECKO_API_KEY` | kosong | API key CoinGecko opsional |

## Pengujian

Jalankan seluruh unit test dengan Python 3.12:

```powershell
& 'C:\Users\HP\AppData\Local\Programs\Python\Python312\python.exe' -m unittest discover -s tests -v
```

Test menggunakan mock dan tidak mengirim order atau melakukan request pasar nyata.

## Struktur Proyek

```text
bot.py                         Entry point dan scheduler M15
config.py                      Konfigurasi environment
data/market.py                 Data pasar dan pembentukan candle
data/news_filter.py            Blackout kalender berita USD
data/cooldown.py               Cooldown sinyal persisten
data/history.py                Penyimpanan dan evaluasi sinyal
signals/indicators.py          Indikator teknikal
signals/engine.py              Skoring MTF, level, dan format sinyal
execution/chart_visualizer.py  Generator chart opsional
telegram_sender.py             Pengiriman pesan dan chart Telegram
tests/                         Unit test tanpa akses jaringan
assets/logo.jpg.jpeg           Logo proyek
```

## Risiko

Sinyal dibuat dari indikator teknikal dan data publik. Ini bukan saran finansial atau jaminan hasil. Periksa kembali kondisi pasar dan tentukan ukuran posisi serta risiko sendiri sebelum mengambil keputusan.
