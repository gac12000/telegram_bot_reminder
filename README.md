# 🤖 RemindME Bot

Bot de Telegram de recordatorios personales con repetición, notas rápidas y cuentas atrás.

---

## ✨ Funciones

| Comando | Descripción |
|---------|------------|
| `/remind` | Recordatorio con fecha, hora y repetición (1d / 3d / 5d / 7d) |
| `/quick` | Recordatorio rápido: `Llamar al médico en 2h` |
| `/list` | Ver y borrar recordatorios activos |
| `/note` | Guardar una nota con título y contenido |
| `/notes` | Ver todas las notas |
| `/countdown` | Cuenta atrás a un evento (cumpleaños, viaje…) |
| `/countdowns` | Ver todas las cuentas atrás con días restantes |
| `/timezone` | Cambiar tu zona horaria |
| `/stats` | Estadísticas personales |
| `/cancel` | Cancelar operación actual |

---

## 🚀 Instalación local

### 1. Crear el bot en Telegram

1. Abre [@BotFather](https://t.me/BotFather) en Telegram
2. Escribe `/newbot`
3. Pon nombre: `RemindME`
4. Pon username: `remindme_tubot` (elige uno disponible)
5. Copia el **token** que te da

### 2. Instalar dependencias

```bash
pip install -r requirements.txt
```

### 3. Configurar el token

**Opción A — Variable de entorno (recomendado):**
```bash
export TELEGRAM_BOT_TOKEN="tu_token_aquí"
python bot.py
```

**Opción B — Editar el archivo:**
Abre `bot.py` y cambia la línea:
```python
TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "YOUR_BOT_TOKEN_HERE")
```
Sustituye `YOUR_BOT_TOKEN_HERE` por tu token.

---

## ☁️ Hosting gratuito 24/7

### 🥇 Recomendado: [Render.com](https://render.com)

Es la mejor opción gratuita actualmente para bots de Telegram en Python.

**Pasos:**

1. Sube el proyecto a GitHub (crea un repo privado)

2. En Render, crea un **Background Worker** (no Web Service):
   - Build command: `pip install -r requirements.txt`
   - Start command: `python bot.py`

3. En la sección **Environment Variables** añade:
   ```
   TELEGRAM_BOT_TOKEN = tu_token_aquí
   ```

4. Deploy. ¡Listo! Funciona 24/7 de forma gratuita.

> ⚠️ El plan gratuito de Render puede tener 750h/mes de límite. Suficiente para un bot personal.

### Alternativa: [Railway.app](https://railway.app)

Similar a Render, también gratuito con límite mensual generoso.

1. Conecta tu GitHub
2. Crea nuevo proyecto desde el repo
3. Añade variable `TELEGRAM_BOT_TOKEN`
4. Deploy automático

---

## 📁 Estructura de archivos

```
remindme_bot/
├── bot.py            # Código principal
├── requirements.txt  # Dependencias
├── reminders.json    # Base de datos (se crea automáticamente)
└── README.md
```

> Los datos se guardan en `reminders.json` en el mismo directorio. En Render/Railway el archivo persiste mientras el servicio esté activo.

---

## 📝 Ejemplos de uso

### Recordatorio con repetición
```
/remind
→ "Tomar pastilla"
→ 25/12/2025
→ 09:00
→ Cada día
```

### Recordatorio rápido
```
/quick
→ "Llamar al banco en 2h"
```
Avisa automáticamente en 2 horas.

### Cuenta atrás
```
/countdown
→ "Vacaciones en Japón"
→ 15/07/2025
```
Muestra: ⏳ Quedan 42 días
