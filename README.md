# Metis

- **Takım Numarası:** Group X
- **Takım Üyeleri:** ...
- **Canlı Uygulama URL:** http://groupX.gdgoncampusyu.com
- **Sunum / Slayt Linki (varsa):** ...

## Test / Demo Hesabı

Giriş gerekmiyor.

## Problem ve Çözüm

TODO (2-3 cümle). Taslak: Öğrenciler ders kitabı ve slaytlarla çalışırken sorularını bir yapay zekâya sormak için ekran görüntüsü alıp bağlamı tekrar anlatmak zorunda. Metis'te PDF, el yazısı notlar ve bir AI öğretmen aynı sonsuz tuval üzerinde: AI sayfada ne olduğunu bilir, kitabı vurgular, el yazısıyla not düşer, el yazısı çözümleri sembolik doğrulayıcıyla kontrol eder ve ne zaman yardım edeceğine kendisi karar verir.

## Agentic Mimari

TODO. See `SCOPE-v2.md` sections 2–3.

- **Kullanılan LLM Sağlayıcı / Model:** Anthropic Claude Opus 5.5 (Tutor), Jev (trigger gate)
- **Agent Araçları (Tools):** ...
- **Çok Adımlı Akış:**
  1. Kullanıcı isteği / davranış olayı alınır -> ...
  2. Agent ilgili aracı / veriyi çağırır -> ...
  3. Sonuç doğrulanır ve kullanıcıya sunulur.

```
UI (React + Excalidraw) -> FastAPI -> [Trigger gate: Jev] -> [Tutor: Claude tool loop] -> Tools / Verifier / Postgres
                       <- SSE stream (text + canvas commands)
```

## Teknoloji Yığını ve Sunucu Yayını

- **Frontend:** React + Vite + TypeScript, Excalidraw
- **Backend:** Python, FastAPI, Anthropic SDK, PyMuPDF, SymPy
- **Veritabanı:** PostgreSQL
- **Deploy Yöntemi:** Docker Compose + Caddy (reverse proxy)
- **Kullanılan Hazır Template / Starter / MCP (varsa):** Vite `react-ts` template, `uv init`, Excalidraw (MIT), `@excalidraw/mermaid-to-excalidraw`

## Kurulum ve Çalıştırma (Lokal)

1. `.env.example` dosyasını `.env` olarak kopyalayıp gerekli anahtarları girin.
2. Tümü Docker ile:
   - `docker compose up --build` → http://localhost
3. Ya da geliştirme modunda (Postgres ayrıca çalışıyor olmalı):
   - Backend: `cd backend && uv sync && uv run fastapi dev app/main.py` (port 8000)
   - Frontend: `cd frontend && npm install && npm run dev` (port 5173, `/api` → 8000)
4. Contract değiştiğinde: `cd frontend && npm run gen:contracts`

## Bilinen Kısıtlar (varsa)

...
