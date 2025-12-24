#!/usr/bin/env python3
import asyncio
import logging
import os
import sys
import requests
import urllib3
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
import aiosqlite
from cryptography.fernet import Fernet

load_dotenv(os.path.join(os.path.dirname(__file__), '.env'))

API_TOKEN = os.getenv('BOT_TOKEN')
ADMIN_ID_STR = os.getenv('ADMIN_ID')
DB_NAME = os.getenv('DB_FILE')
KEY_NAME = os.getenv('KEY_FILE')

if not API_TOKEN or not ADMIN_ID_STR or not DB_NAME or not KEY_NAME:
    sys.exit("Error: One of the environment variables is missing. Check .env file.")

ADMIN_ID = int(ADMIN_ID_STR)
DB_FILE = os.path.join(os.path.dirname(__file__), DB_NAME)
KEY_FILE = os.path.join(os.path.dirname(__file__), KEY_NAME)
LOGIN_URL = 'https://camex.ge/?module=login'
PROFILE_URL = 'https://camex.ge/?module=profile&lang=en&t=3'

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# --- СЛОВАРЬ ТЕКСТОВ ---
TEXTS = {
    'ru': {
        'ask_email': (
            "👋 Привет! Я буду проверять твои посылки в Camex.\n\n"
            "Чтобы начать, мне нужны твои данные для входа в личный кабинет.\n"
            "🔐 <b>Безопасность:</b> Твой пароль сохраняется в зашифрованном виде. "
            "Я использую его только для автоматического входа.\n\n"
            "Введите ваш <b>Email</b> от Camex:"
        ),
        'ask_pass': "Отлично. Теперь введите <b>Пароль</b> (он сразу будет удалён из чата):",
        'check_wait': "🔄 Проверяю данные, подождите...",
        'login_error': "❌ Ошибка входа! Неверный логин или пароль. Попробуйте снова /start",
        'tech_error': "⚠️ Техническая ошибка соединения с сайтом. Попробуйте позже /start",
        'success': "✅ <b>Успешно!</b>\n\n🚛 Посылок в пути: <b>{transit}</b> шт.\n📦 Готово к выдаче: <b>{count}</b> шт.\n\nТеперь вы будете получать уведомления, как только посылка придет в офис.",
        'btn_disable': "🔕 Отключить уведомления",
        'disabled': "🔕 Уведомления отключены. Чтобы включить снова, нажмите /start",
        'notify_title': "📦 <b>Пришла посылка!</b>\nПриходите в офис Camex.\nВсего посылок: {count}",
        'need_reg': "Сначала зарегистрируйтесь через /start",
        'already_reg': "✋ <b>Вы уже зарегистрированы!</b>\n\n📧 Email: <b>{email}</b> // 🔔 Уведомления о новых посылках: <b>{status}</b>",
        'btn_reset': "🔄 Сменить аккаунт / Язык || 🔄 ანგარიშის / ენის შეცვლა"
    },
    'ka': {
        'ask_email': (
            "👋 გამარჯობა! მე შევამოწმებ თქვენს ამანათებს Camex-ში.\n\n"
            "დასაწყებად მჭირდება თქვენი პირადი კაბინეტის მონაცემები.\n"
            "🔐 <b>უსაფრთხოება:</b> თქვენი პაროლი ინახება დაშიფრული სახით. "
            "მე მას ვიყენებ მხოლოდ ავტომატური შესვლისთვის.\n\n"
            "შეიყვანეთ თქვენი Camex-ის <b>ელ-ფოსტა</b>:"
        ),
        'ask_pass': "შესანიშნავია. ახლა შეიყვანეთ <b>პაროლი</b> (ის მაშინვე წაიშლება ჩატიდან):",
        'check_wait': "🔄 მიმდინარეობს მონაცემების შემოწმება...",
        'login_error': "❌ შესვლა ვერ მოხერხდა! არასწორი მეილი ან პაროლი. სცადეთ თავიდან /start",
        'tech_error': "⚠️ ტექნიკური ხარვეზი საიტთან დაკავშირებით. სცადეთ მოგვიანებით /start",
        'success': "✅ <b>წარმატება!</b>\n\n🚛 გზაშია: <b>{transit}</b> ც.\n📦 ოფისშია: <b>{count}</b> ც.\n\nთქვენ მიიღებთ შეტყობინებას, როგორც კი ამანათი ოფისში მივა.",
        'btn_disable': "🔕 შეტყობინებების გამორთვა",
        'disabled': "🔕 შეტყობინებები გამორთულია. ჩასართავად დააჭირეთ /start",
        'notify_title': "📦 <b>ამანათი მოვიდა!</b>\nმიაკითხეთ Camex-ის ოფისს.\nსულ ამანათები: {count}",
        'need_reg': "ჯერ გაიარეთ რეგისტრაცია: /start",
        'already_reg': "✋ <b>თქვენ უკვე დარეგისტრირებული ხართ!</b>\n\n📧 Email: <b>{email}</b> // 🔔 შეტყობინებები ახალი ამანათების შესახებ: <b>{status}</b>",
        'btn_reset': "🔄 ანგარიშის / ენის შეცვლა || 🔄 Сменить аккаунт / Язык"
    }
}

# --- БЕЗОПАСНОСТЬ (ШИФРОВАНИЕ) ---
def load_key():
    if not os.path.exists(KEY_FILE):
        key = Fernet.generate_key()
        with open(KEY_FILE, "wb") as key_file:
            key_file.write(key)
    else:
        with open(KEY_FILE, "rb") as key_file:
            key = key_file.read()
    return key

CIPHER_SUITE = Fernet(load_key())

def encrypt_password(password):
    return CIPHER_SUITE.encrypt(password.encode()).decode()

def decrypt_password(encrypted_password):
    return CIPHER_SUITE.decrypt(encrypted_password.encode()).decode()

# --- ИНИЦИАЛИЗАЦИЯ БД ---
async def init_db():
    async with aiosqlite.connect(DB_FILE) as db:
        await db.execute('''
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                email TEXT,
                password TEXT,
                last_count INTEGER DEFAULT 0,
                is_active BOOLEAN DEFAULT 1,
                language TEXT DEFAULT 'ru'
            )
        ''')
        try:
            await db.execute('ALTER TABLE users ADD COLUMN language TEXT DEFAULT "ru"')
        except Exception:
            pass
        await db.commit()

# --- ПАРСЕР ---
def check_camex_sync(email, password):
    session = requests.Session()
    session.headers.update({'User-Agent': 'Mozilla/5.0 (Bot)'})

    try:
        login_page = session.get(LOGIN_URL, verify=False)
        soup = BeautifulSoup(login_page.text, 'html.parser')
        
        form = None
        for f in soup.find_all('form'):
            if f.find('input', {'type': 'password'}):
                form = f; break
        if not form: return -2

        payload = {}
        for inp in form.find_all('input'):
            name = inp.get('name')
            if not name: continue
            if 'mail' in name.lower() or 'user' in name.lower() or 'login' in name.lower():
                payload[name] = email
            elif 'pass' in name.lower() or inp.get('type') == 'password':
                payload[name] = password
            else:
                payload[name] = inp.get('value', '')

        action = form.get('action')
        post_url = action if action else LOGIN_URL
        if not post_url.startswith('http'):
            post_url = "https://camex.ge" + ('/' + post_url if not post_url.startswith('/') else post_url)

        response = session.post(post_url, data=payload, verify=False)
        if 'type="password"' in response.text and 'logout' not in response.text.lower():
            return -1 # Неверный пароль

        profile_page = session.get(PROFILE_URL, verify=False)
        p_soup = BeautifulSoup(profile_page.text, 'html.parser')
        
        received_count = 0
        link_received = p_soup.find('a', href=lambda x: x and 't=3' in x)
        if link_received:
            span = link_received.find('span', class_='num')
            if span: received_count = int(span.text.strip())
            
        transit_count = 0
        link_transit = p_soup.find('a', href=lambda x: x and 't=2' in x)
        if link_transit:
            span = link_transit.find('span', class_='num')
            if span: transit_count = int(span.text.strip())
            
        if not link_received and not link_transit:
             return -2 
             
        return (received_count, transit_count)

    except Exception as e:
        logger.error(f"Error checking camex for {email}: {e}")
        return -2

# --- TELEGRAM BOT  ---
bot = Bot(token=API_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

class RegForm(StatesGroup):
    language = State()
    email = State()
    password = State()

@dp.message(Command("start"))
async def cmd_start(message: types.Message, state: FSMContext):
    user_id = message.from_user.id
    
    async with aiosqlite.connect(DB_FILE) as db:
        async with db.execute('SELECT email, is_active, language FROM users WHERE user_id = ?', (user_id,)) as cursor:
            row = await cursor.fetchone()
    
    if row:
        email, is_active, lang = row
        if not lang: lang = 'ru'
        t = TEXTS[lang]
        
        status_text = "ON ✅" if is_active else "OFF 🔕"
        
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=t['btn_reset'], callback_data="reset_registration")]
        ])
        
        await message.answer(
            t['already_reg'].format(email=email, status=status_text),
            parse_mode="HTML",
            reply_markup=keyboard
        )
    else:
        await start_registration_flow(message, state)

async def start_registration_flow(message: types.Message, state: FSMContext):
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="ქართული 🇬🇪", callback_data="lang_ka"),
            InlineKeyboardButton(text="Русский 🇷🇺", callback_data="lang_ru")
        ]
    ])
    if isinstance(message, types.CallbackQuery):
        await message.message.edit_text(
            "გამარჯობა! აირჩიეთ ენა 👇\nПривет! Выберите язык 👇",
            reply_markup=keyboard
        )
    else:
        await message.answer(
            "გამარჯობა! აირჩიეთ ენა 👇\nПривет! Выберите язык 👇",
            reply_markup=keyboard
        )
    await state.clear()

@dp.callback_query(F.data == "reset_registration")
async def reset_reg_handler(callback: types.CallbackQuery, state: FSMContext):
    await start_registration_flow(callback, state)
    await callback.answer()

@dp.callback_query(F.data.startswith("lang_"))
async def process_language_selection(callback: types.CallbackQuery, state: FSMContext):
    lang_code = callback.data.split("_")[1]
    await state.update_data(lang=lang_code)
    
    t = TEXTS[lang_code]
    
    await callback.message.edit_text(
        f"🔐 <b>Camex Bot</b>\n\n{t['ask_email']}",
        parse_mode="HTML"
    )
    await state.set_state(RegForm.email)

@dp.message(RegForm.email)
async def process_email(message: types.Message, state: FSMContext):
    data = await state.get_data()
    lang = data.get('lang', 'ru')
    
    await state.update_data(email=message.text.strip())
    await message.answer(TEXTS[lang]['ask_pass'], parse_mode="HTML")
    await state.set_state(RegForm.password)

@dp.message(RegForm.password)
async def process_password(message: types.Message, state: FSMContext):
    password = message.text.strip()
    data = await state.get_data()
    email = data['email']
    lang = data.get('lang', 'ru')
    user_id = message.from_user.id
    t = TEXTS[lang]

    try:
        await message.delete()
    except:
        pass

    msg = await message.answer(t['check_wait'])

    result = await asyncio.to_thread(check_camex_sync, email, password)

    if isinstance(result, int):
        if result == -1:
            await msg.edit_text(t['login_error'])
        else:
            await msg.edit_text(t['tech_error'])
        await state.clear()
        return

    rec_count, transit_count = result

    enc_pass = encrypt_password(password)
    
    async with aiosqlite.connect(DB_FILE) as db:
        await db.execute('''
            INSERT OR REPLACE INTO users (user_id, email, password, last_count, is_active, language)
            VALUES (?, ?, ?, ?, 1, ?)
        ''', (user_id, email, enc_pass, rec_count, lang))
        await db.commit()

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t['btn_disable'], callback_data="disable_notify")]
    ])

    await msg.edit_text(
        t['success'].format(count=rec_count, transit=transit_count),
        parse_mode="HTML",
        reply_markup=keyboard
    )
    await state.clear()

@dp.callback_query(F.data == "disable_notify")
async def disable_notifications(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    
    lang = 'ru'
    async with aiosqlite.connect(DB_FILE) as db:
        async with db.execute('SELECT language FROM users WHERE user_id = ?', (user_id,)) as cursor:
            row = await cursor.fetchone()
            if row and row[0]: lang = row[0]
        
        await db.execute('UPDATE users SET is_active = 0 WHERE user_id = ?', (user_id,))
        await db.commit()
    
    await callback.message.edit_text(TEXTS[lang]['disabled'])
    await callback.answer()

# --- ФОНОВАЯ ЗАДАЧА ---
async def background_checker():
    while True:
        await asyncio.sleep(3600)

        logger.info("Starting background check...")
        async with aiosqlite.connect(DB_FILE) as db:
            async with db.execute('SELECT user_id, email, password, last_count, language FROM users WHERE is_active = 1') as cursor:
                users = await cursor.fetchall()
        
        for user in users:
            user_id, email, enc_pass, last_count, lang = user
            if not lang: lang = 'ru'
            t = TEXTS[lang]
            
            try:
                dec_pass = decrypt_password(enc_pass)
                result = await asyncio.to_thread(check_camex_sync, email, dec_pass)
                
                if isinstance(result, int): continue

                rec_count, _ = result 

                
                if rec_count > 0 and rec_count != last_count:
                    try:
                        keyboard = InlineKeyboardMarkup(inline_keyboard=[
                            [InlineKeyboardButton(text=t['btn_disable'], callback_data="disable_notify")]
                        ])
                        await bot.send_message(
                            user_id, 
                            t['notify_title'].format(count=rec_count),
                            parse_mode="HTML",
                            reply_markup=keyboard
                        )
                    except Exception as e:
                        logger.error(f"Cannot send msg to {user_id}: {e}")
                
                if rec_count != last_count:
                    async with aiosqlite.connect(DB_FILE) as db:
                        await db.execute('UPDATE users SET last_count = ? WHERE user_id = ?', (rec_count, user_id))
                        await db.commit()
            except Exception as e:
                logger.error(f"Error processing user {user_id}: {e}")
            
            await asyncio.sleep(5) 

# --- MAIN ---
async def main():
    await init_db()
    asyncio.create_task(background_checker())
    await dp.start_polling(bot)

if __name__ == '__main__':
    asyncio.run(main())
