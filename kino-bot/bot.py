import asyncio, json, logging, os
from pathlib import Path

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import Message

TOKEN = os.environ["BOT_TOKEN"]
ADMINS = {int(x) for x in os.environ.get("ADMIN_IDS", "").split(",") if x.strip()}
DB = Path(os.environ.get("DB_PATH", "movies.json"))

dp = Dispatcher()


def load() -> dict:
    return json.loads(DB.read_text("utf-8")) if DB.exists() else {}


def save(data: dict) -> None:
    DB.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")


@dp.message(CommandStart())
async def start(m: Message):
    await m.answer("🎬 Kino botga xush kelibsiz!\nKino kodini yuboring (masalan: 101).")


@dp.message(Command("list"))
async def list_movies(m: Message):
    movies = load()
    if not movies:
        return await m.answer("Hozircha kinolar yo'q.")
    await m.answer("\n".join(f"{k} — {v['title']}" for k, v in movies.items()))


@dp.message(Command("del"))
async def delete(m: Message):
    if m.from_user.id not in ADMINS:
        return
    code = (m.text.split(maxsplit=1) + [""])[1].strip()
    movies = load()
    if movies.pop(code, None):
        save(movies)
        await m.answer(f"🗑 {code} o'chirildi.")
    else:
        await m.answer("Bunday kod topilmadi.")


# Admin: send a video with caption "KOD | Nomi" to add a movie
@dp.message(F.video | F.document)
async def add(m: Message):
    if m.from_user.id not in ADMINS:
        return
    caption = m.caption or ""
    if "|" not in caption:
        return await m.answer("Izoh formati: `KOD | Kino nomi`", parse_mode="Markdown")
    code, title = (s.strip() for s in caption.split("|", 1))
    file = m.video or m.document
    movies = load()
    movies[code] = {"title": title, "file_id": file.file_id, "kind": "video" if m.video else "document"}
    save(movies)
    await m.answer(f"✅ Qo'shildi: {code} — {title}")


@dp.message(F.text)
async def get_movie(m: Message):
    movie = load().get(m.text.strip())
    if not movie:
        return await m.answer("❌ Bunday kodli kino topilmadi.")
    send = m.answer_video if movie["kind"] == "video" else m.answer_document
    await send(movie["file_id"], caption=f"🎬 {movie['title']}")


async def main():
    logging.basicConfig(level=logging.INFO)
    await dp.start_polling(Bot(TOKEN))


if __name__ == "__main__":
    asyncio.run(main())
