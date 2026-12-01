"""
Post Maker — private personal bot.
aiogram 3 + MongoDB (Motor).  Languages: English, Hindi, Nepali.
Link Post, New Post, per-channel "Top message", queue, history — nothing else.
"""
import asyncio, copy, html, io, json, logging, os, re, secrets, time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

import aiohttp
from aiohttp import web
from motor.motor_asyncio import AsyncIOMotorClient
from aiogram import BaseMiddleware, Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramAPIError, TelegramRetryAfter
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (BufferedInputFile, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup,
                           KeyboardButton, Message, ReplyKeyboardMarkup)

try:
    import uvloop
    uvloop.install()
except Exception:
    pass

logging.basicConfig(level=logging.INFO)
log_ = logging.getLogger("postbot")

# ───────────────────────── CONFIG ─────────────────────────
TOKEN = os.environ["BOT_TOKEN"]
MONGO = os.environ["MONGO_URI"]
OWNER = int(os.environ["ADMIN_ID"])                 # you: the only admin
STORAGE = int(os.getenv("STORAGE_CHANNEL", "0"))    # optional private channel: backups
LOGCH = int(os.getenv("LOG_CHANNEL", "0"))          # optional private channel: events
PORT = int(os.getenv("PORT", "10000"))
db = AsyncIOMotorClient(MONGO)[os.getenv("DB_NAME", "postmaker")]
bot: Bot = None
BOT_ID = 0
esc = html.escape

DEFAULTS = {"_id": "main", "maintenance": False, "maint_msg": "", "allowed": [],
            "banner": "", "banner_skip": False, "intro": "", "last_backup": 0}
CFG: dict = {}


async def load_cfg():
    global CFG
    CFG = {**copy.deepcopy(DEFAULTS), **(await db.settings.find_one({"_id": "main"}) or {})}


async def save_cfg():
    await db.settings.replace_one({"_id": "main"}, CFG, upsert=True)


def is_admin(uid):
    return uid == OWNER


TASKS = set()


def bg(coro):
    t_ = asyncio.create_task(coro)
    TASKS.add(t_)
    t_.add_done_callback(TASKS.discard)


async def log(text):
    if LOGCH:
        try:
            await bot.send_message(LOGCH, text)
        except Exception:
            pass


# ───────────────────────── LANGUAGES ─────────────────────────
EN = {
    "ask_buttons": "🔘 Send buttons, one row per line:\n<code>Text - https://link.com</code>\nSeveral in a row: <code>A - url | B - url</code>\n\nSend <code>clear</code> to remove.",
    "ask_caption": "✏️ Send the new caption (formatting supported). Send <code>clear</code> to empty it.",
    "ask_channel": "➕ Make this bot an admin of your channel (with post permission), then send the channel @username / ID or forward any message from it.",
    "ask_content": "📝 Send the post now: text, photo, video, document, audio or GIF.\n\nFormatting works.",
    "ask_repeat": "🔁 Repeat?",
    "ask_time": "⏰ Send the time (your timezone: UTC{tz}).\nExamples: <code>18:30</code> • <code>2026-12-01 09:00</code> • <code>+30m</code> • <code>+2h</code>",
    "b_add": "➕ Add",
    "b_addmsg": "➕ Add message",
    "b_admin": "🛠 Admin",
    "b_all": "All",
    "b_autotitle": "🔎 Auto-title: {s}",
    "b_back": "⬅️ Back",
    "b_buttons": "🔘 Buttons",
    "b_cancel": "❌ Discard",
    "b_caption": "✏️ Caption",
    "b_change": "✏️ Change",
    "b_channels": "📢 Channels",
    "b_chsel": "📢 Channels ({n})",
    "b_clear": "🧹 Clear",
    "b_contact": "📩 Contact",
    "b_customtext": "✍️ Custom text",
    "b_day": "📅 Days",
    "b_delete": "🗑 Remove",
    "b_done": "✅ Done",
    "b_duration": "⏳ Duration",
    "b_edit": "✏️ Edit links",
    "b_forever": "♾ Until I remove",
    "b_fresh": "🆕 New",
    "b_hide": "🚫 Hide",
    "b_hist": "🕘 History",
    "b_hour": "🕐 Hours",
    "b_lang": "🌐 Language",
    "b_linkpost": "🔗 Link Post",
    "b_menu": "🏠 Menu",
    "b_min": "⏱ Minutes",
    "b_new": "📝 New Post",
    "b_no": "No, only now",
    "b_none": "🚫 None",
    "b_olabel": "🏷 Ours text",
    "b_one": "📦 All in one",
    "b_open": "📂 Open",
    "b_ours": "🔗 Ours link",
    "b_queue": "⏰ Queue",
    "b_remove": "🗑 Remove",
    "b_rename": "✏️ Rename",
    "b_resume": "▶️ Resume",
    "b_rm_no": "❌ No",
    "b_rm_yes": "🗑 Yes, remove",
    "b_same": "↩️ Same as before: @{x}",
    "b_saveonly": "💾 Save only (don't run)",
    "b_sched": "⏰ Schedule",
    "b_send": "🚀 Send now",
    "b_sep": "✂️ Separate ({n} posts)",
    "b_settings": "⚙️ Settings",
    "b_tags": "🏷 Hashtags",
    "b_tags_toggle": "🔘 Hashtags: {s}",
    "b_top": "📣 Top message",
    "b_top_toggle": "📣 Top: {s}",
    "b_tz": "🕒 Timezone",
    "b_yes": "✅ Yes, save",
    "bad_buttons": "❌ Invalid format. Try again.",
    "bad_time": "❌ Invalid time.",
    "ch_card": "📢 <b>{title}</b>\n🆔 <code>{id}</code>\n\n💎 Ours: {ours}\n🏷 Text: {label}\n📩 Contact: {contact}\n📣 Top message: {top}",
    "ch_fail": "❌ Couldn't link: {why}",
    "ch_list2": "📢 <b>Your channels</b> ({n})",
    "ch_none": "You haven't linked any channel yet.",
    "ch_ok": "✅ Channel <b>{title}</b> linked.",
    "ch_rm_q": "🗑 Remove this channel from the bot? (Nothing is deleted from Telegram.)",
    "choose_lang": "🌐 Choose your language",
    "deleted": "🗑 Deleted.",
    "empty_post": "⚠️ Post is empty.",
    "expired": "⚠️ Session expired. Start again.",
    "hist_empty": "📭 No posts yet.",
    "hist_title": "🕘 <b>Recent posts</b>",
    "intro": "🤖 <b>Post Maker Bot</b>\nYour premium channel post studio.\n\n✨ <b>Main features</b>\n📝 Post Studio — live preview, styles, buttons\n⏰ Smart Scheduler — daily &amp; weekly posts\n🔗 Link Post — premium link formatting\n📋 22 ready-made templates\n📢 Multi-channel posting in one tap\n🏷 Tags • 🌐 English / हिन्दी / नेपाली\n\n👇 Choose an option to begin",
    "lp_ask_contact": "📩 Send the contact username to show, e.g. <code>@EasyConnectsBot</code>.",
    "lp_ask_label": "🏷 Send the label shown before your link, e.g. <code>𝗢ᴜʀ'ꜱ</code> or <code>Join Us</code>.\nSend <code>clear</code> for the default.",
    "lp_ask_links": "📥 Send your links (up to {max}) in one message.\nOptional title before a link:\n<code>Episode 1 https://t.me/...</code>",
    "lp_ask_ours": "💎 Send <b>our channel link</b> (https://… or t.me/…).",
    "lp_bad_link": "❌ Send a valid link (https://… or t.me/…).",
    "lp_bad_user": "❌ Send a valid username (letters, numbers, _).",
    "lp_done": "✅ Link posts sent: {ok}/{n}.",
    "lp_drip_ok": "✅ {n} posts scheduled, one every {m}. See ⏰ Queue.",
    "lp_dupes": "🧹 Removed {d} duplicate link(s).",
    "lp_edit_title": "✏️ Tap a link to edit:",
    "lp_every_bad": "❌ Send a whole number (up to 30 days in total).",
    "lp_found": "✅ Found <b>{n}</b> links.\n\nShould I make a separate post for each link?",
    "lp_label_title": "🏷 Pick the text shown before your link (saved for this channel):",
    "lp_none": "❌ No links found. Send again.",
    "lp_num": "🔢 Post one every how many {unit}?\nPick a number or tap ✍️ Other.",
    "lp_pick_ch": "📢 Post to which channel?",
    "lp_ready2": "✅ <b>{n}</b> post(s) ready for <b>{ch}</b> (preview above).",
    "lp_rename_ask": "✏️ Send the new title (or <code>clear</code>).",
    "lp_setup": "🆕 <b>{title}</b> isn't set up yet.\nLet's save its details once — you won't be asked again.",
    "lp_titles": "🔎 Reading channel names…",
    "lp_tm_title": "📣 Top message for this batch:",
    "lp_topline": "📣 Top message: {m}",
    "maint": "🛠 The bot is under maintenance.",
    "menu_title": "🏠 <b>Main menu</b>",
    "no_channel": "⚠️ Link a channel first (📢 Channels).",
    "posted": "✅ Posted to {ok} channel(s). Failed: {bad}",
    "queue_empty": "📭 Your queue is empty.",
    "queue_title": "⏰ <b>Your scheduled posts</b>",
    "rep_daily": "Daily",
    "rep_none": "Once",
    "rep_weekly": "Weekly",
    "resume_q": "📝 You have an unfinished draft. Continue?",
    "rk_ready": "⌨️ Quick buttons are ready below 👇",
    "sched_done": "⏰ Scheduled post sent: {ok} ok, {bad} failed.",
    "scheduled": "✅ Scheduled for {when} ({rep}).",
    "sel_ch": "📢 Select channels:",
    "sending": "⏳ Sending...",
    "set_title": "⚙️ <b>Settings</b>\n🌐 Language: {lang}\n🕒 Timezone: UTC{tz}\n🏷 Hashtags: {tags}\n🔎 Auto-title: {at}",
    "studio": "🎛 <b>New Post</b>\nType: {type} • Buttons: {btn}\nChannels: {chs}\nTop message: {top}",
    "tags_ask": "✏️ Send your tag(s), e.g. <code>#mychannel #deals</code>",
    "tags_title": "🏷 <b>Hashtags</b>\nAdded at the bottom of every post.\nCurrent: {sel}",
    "tm_a_btn": "✅ Use the saved one",
    "tm_auto": "saved one (if active)",
    "tm_n_btn": "🚫 None this time",
    "tm_none": "none",
    "tm_o_btn": "📝 Write a one-time message",
    "tm_once": "one-time",
    "too_long": "⚠️ Too long (max {n} chars).",
    "top_expired": "expired",
    "top_forever": "active, no expiry",
    "top_none": "none",
    "top_off": "off",
    "top_until": "active until {x}",
    "tp_ask": "📝 Send the message to show on top of your posts (formatting works).",
    "tp_dur": "⏳ How long should it stay on top?",
    "tp_pick": "📣 Choose a channel for its top message:",
    "tp_title": "📣 <b>Top message</b> — {ch}\nStatus: {status}\n\nThis text goes at the very top of your Link Posts and New Posts. Tap a message to run it; ✅ marks the active one.",
    "tz_ask": "✍️ Send your offset, e.g. <code>+5:45</code> or <code>-3</code>",
    "tz_bad": "Use e.g. +5:30",
    "tz_other": "✍️ Other",
    "tz_title": "🕒 Choose your timezone",
    "u_day": "d",
    "u_hour": "h",
    "u_min": "min",
    "w_day": "days",
    "w_hour": "hours",
    "w_min": "minutes"
}

HI = {
    "ask_buttons": "🔘 बटन भेजें, हर लाइन में एक पंक्ति:\n<code>नाम - https://link.com</code>\nएक पंक्ति में कई: <code>A - url | B - url</code>\n\nहटाने के लिए <code>clear</code> भेजें।",
    "ask_caption": "✏️ नया कैप्शन भेजें (फ़ॉर्मेटिंग चलेगी)। खाली करने के लिए <code>clear</code> भेजें।",
    "ask_channel": "➕ बॉट को अपने चैनल में एडमिन बनाएँ (पोस्ट की अनुमति के साथ), फिर चैनल का @username / ID भेजें या उससे कोई मैसेज फ़ॉरवर्ड करें।",
    "ask_content": "📝 अब पोस्ट भेजें: टेक्स्ट, फोटो, वीडियो, डॉक्यूमेंट, ऑडियो या GIF।\n\nफ़ॉर्मेटिंग चलेगी।",
    "ask_repeat": "🔁 दोहराना है?",
    "ask_time": "⏰ समय भेजें (आपका टाइमज़ोन: UTC{tz})।\nउदाहरण: <code>18:30</code> • <code>2026-12-01 09:00</code> • <code>+30m</code> • <code>+2h</code>",
    "b_add": "➕ जोड़ें",
    "b_addmsg": "➕ संदेश जोड़ें",
    "b_admin": "🛠 एडमिन",
    "b_all": "सभी",
    "b_autotitle": "🔎 ऑटो-टाइटल: {s}",
    "b_back": "⬅️ वापस",
    "b_buttons": "🔘 बटन",
    "b_cancel": "❌ रद्द करें",
    "b_caption": "✏️ कैप्शन",
    "b_change": "✏️ बदलें",
    "b_channels": "📢 चैनल",
    "b_chsel": "📢 चैनल ({n})",
    "b_clear": "🧹 साफ़ करें",
    "b_contact": "📩 कॉन्टैक्ट",
    "b_customtext": "✍️ अपना टेक्स्ट",
    "b_day": "📅 दिन",
    "b_delete": "🗑 हटाएँ",
    "b_done": "✅ पूरा",
    "b_duration": "⏳ अवधि",
    "b_edit": "✏️ लिंक बदलें",
    "b_forever": "♾ मैं हटाऊँ तब तक",
    "b_fresh": "🆕 नई",
    "b_hide": "🚫 छिपाएँ",
    "b_hist": "🕘 इतिहास",
    "b_hour": "🕐 घंटे",
    "b_lang": "🌐 भाषा",
    "b_linkpost": "🔗 लिंक पोस्ट",
    "b_menu": "🏠 मेनू",
    "b_min": "⏱ मिनट",
    "b_new": "📝 नई पोस्ट",
    "b_no": "नहीं, अभी के लिए",
    "b_none": "🚫 कोई नहीं",
    "b_olabel": "🏷 Ours टेक्स्ट",
    "b_one": "📦 सब एक में",
    "b_open": "📂 खोलें",
    "b_ours": "🔗 Ours लिंक",
    "b_queue": "⏰ कतार",
    "b_remove": "🗑 हटाएँ",
    "b_rename": "✏️ नाम बदलें",
    "b_resume": "▶️ जारी रखें",
    "b_rm_no": "❌ नहीं",
    "b_rm_yes": "🗑 हाँ, हटाएँ",
    "b_same": "↩️ पहले जैसा: @{x}",
    "b_saveonly": "💾 सिर्फ़ सेव करें (चालू नहीं)",
    "b_sched": "⏰ शेड्यूल",
    "b_send": "🚀 अभी भेजें",
    "b_sep": "✂️ अलग-अलग ({n} पोस्ट)",
    "b_settings": "⚙️ सेटिंग",
    "b_tags": "🏷 हैशटैग",
    "b_tags_toggle": "🔘 हैशटैग: {s}",
    "b_top": "📣 टॉप मैसेज",
    "b_top_toggle": "📣 टॉप: {s}",
    "b_tz": "🕒 टाइमज़ोन",
    "b_yes": "✅ हाँ, सेव करें",
    "bad_buttons": "❌ गलत फ़ॉर्मेट। फिर कोशिश करें।",
    "bad_time": "❌ गलत समय।",
    "ch_card": "📢 <b>{title}</b>\n🆔 <code>{id}</code>\n\n💎 Ours: {ours}\n🏷 टेक्स्ट: {label}\n📩 कॉन्टैक्ट: {contact}\n📣 टॉप मैसेज: {top}",
    "ch_fail": "❌ जोड़ नहीं सका: {why}",
    "ch_list2": "📢 <b>आपके चैनल</b> ({n})",
    "ch_none": "आपने अभी कोई चैनल नहीं जोड़ा।",
    "ch_ok": "✅ चैनल <b>{title}</b> जुड़ गया।",
    "ch_rm_q": "🗑 इस चैनल को बॉट से हटाएँ? (टेलीग्राम से कुछ डिलीट नहीं होगा।)",
    "choose_lang": "🌐 अपनी भाषा चुनें",
    "deleted": "🗑 डिलीट हुआ।",
    "empty_post": "⚠️ पोस्ट खाली है।",
    "expired": "⚠️ सेशन समाप्त। फिर शुरू करें।",
    "hist_empty": "📭 अभी कोई पोस्ट नहीं।",
    "hist_title": "🕘 <b>हाल की पोस्ट</b>",
    "intro": "🤖 <b>Post Maker Bot</b>\nआपका प्रीमियम चैनल पोस्ट स्टूडियो।\n\n✨ <b>मुख्य सुविधाएँ</b>\n📝 पोस्ट स्टूडियो — लाइव प्रीव्यू, स्टाइल, बटन\n⏰ स्मार्ट शेड्यूलर — रोज़ाना और साप्ताहिक पोस्ट\n🔗 लिंक पोस्ट — प्रीमियम लिंक फ़ॉर्मेट\n📋 22 तैयार टेम्पलेट\n📢 एक टैप में कई चैनल पर पोस्ट\n🏷 टैग • 🌐 English / हिन्दी / नेपाली\n\n👇 शुरू करने के लिए विकल्प चुनें",
    "lp_ask_contact": "📩 दिखाने के लिए कॉन्टैक्ट यूज़रनेम भेजें, जैसे <code>@EasyConnectsBot</code>।",
    "lp_ask_label": "🏷 अपने लिंक से पहले दिखने वाला लेबल भेजें, जैसे <code>𝗢ᴜʀ'ꜱ</code> या <code>Join Us</code>।\nडिफ़ॉल्ट के लिए <code>clear</code> भेजें।",
    "lp_ask_links": "📥 अपने लिंक (अधिकतम {max}) एक ही मैसेज में भेजें।\nचाहें तो लिंक से पहले शीर्षक लिखें:\n<code>Episode 1 https://t.me/...</code>",
    "lp_ask_ours": "💎 <b>हमारे चैनल का लिंक</b> भेजें (https://… या t.me/…)।",
    "lp_bad_link": "❌ सही लिंक भेजें (https://… या t.me/…)।",
    "lp_bad_user": "❌ सही यूज़रनेम भेजें (अक्षर, अंक, _)।",
    "lp_done": "✅ लिंक पोस्ट भेजी गईं: {ok}/{n}।",
    "lp_drip_ok": "✅ {n} पोस्ट शेड्यूल हुईं, हर {m} में एक। ⏰ कतार देखें।",
    "lp_dupes": "🧹 {d} डुप्लिकेट लिंक हटाए गए।",
    "lp_edit_title": "✏️ बदलने के लिए लिंक चुनें:",
    "lp_every_bad": "❌ पूरी संख्या भेजें (कुल अधिकतम 30 दिन)।",
    "lp_found": "✅ <b>{n}</b> लिंक मिले।\n\nक्या हर लिंक की अलग पोस्ट बनाऊँ?",
    "lp_label_title": "🏷 अपने लिंक से पहले दिखने वाला टेक्स्ट चुनें (इस चैनल के लिए सेव होगा):",
    "lp_none": "❌ कोई लिंक नहीं मिला। फिर भेजें।",
    "lp_num": "🔢 हर कितने {unit} में एक पोस्ट?\nसंख्या चुनें या ✍️ अन्य दबाएँ।",
    "lp_pick_ch": "📢 किस चैनल पर पोस्ट करें?",
    "lp_ready2": "✅ <b>{ch}</b> के लिए <b>{n}</b> पोस्ट तैयार (ऊपर प्रीव्यू)।",
    "lp_rename_ask": "✏️ नया शीर्षक भेजें (या <code>clear</code>)।",
    "lp_setup": "🆕 <b>{title}</b> अभी सेट नहीं है।\nइसकी जानकारी एक बार सेव करें — दोबारा नहीं पूछूँगा।",
    "lp_titles": "🔎 चैनल के नाम पढ़ रहा हूँ…",
    "lp_tm_title": "📣 इस बैच के लिए टॉप मैसेज:",
    "lp_topline": "📣 टॉप मैसेज: {m}",
    "maint": "🛠 बॉट अभी मेंटेनेंस में है।",
    "menu_title": "🏠 <b>मुख्य मेनू</b>",
    "no_channel": "⚠️ पहले चैनल जोड़ें (📢 चैनल)।",
    "posted": "✅ {ok} चैनल में पोस्ट हुआ। विफल: {bad}",
    "queue_empty": "📭 आपकी कतार खाली है।",
    "queue_title": "⏰ <b>आपकी शेड्यूल पोस्ट</b>",
    "rep_daily": "रोज़",
    "rep_none": "एक बार",
    "rep_weekly": "साप्ताहिक",
    "resume_q": "📝 आपका एक अधूरा ड्राफ्ट है। जारी रखें?",
    "rk_ready": "⌨️ क्विक बटन नीचे तैयार हैं 👇",
    "sched_done": "⏰ शेड्यूल पोस्ट भेजी गई: {ok} सफल, {bad} विफल।",
    "scheduled": "✅ {when} के लिए शेड्यूल हुआ ({rep})।",
    "sel_ch": "📢 चैनल चुनें:",
    "sending": "⏳ भेजा जा रहा है...",
    "set_title": "⚙️ <b>सेटिंग</b>\n🌐 भाषा: {lang}\n🕒 टाइमज़ोन: UTC{tz}\n🏷 हैशटैग: {tags}\n🔎 ऑटो-टाइटल: {at}",
    "studio": "🎛 <b>नई पोस्ट</b>\nप्रकार: {type} • बटन: {btn}\nचैनल: {chs}\nटॉप मैसेज: {top}",
    "tags_ask": "✏️ अपने टैग भेजें, जैसे <code>#mychannel #deals</code>",
    "tags_title": "🏷 <b>हैशटैग</b>\nहर पोस्ट के नीचे जुड़ते हैं।\nअभी: {sel}",
    "tm_a_btn": "✅ सेव किया हुआ इस्तेमाल करें",
    "tm_auto": "सेव किया हुआ (अगर चालू)",
    "tm_n_btn": "🚫 इस बार कोई नहीं",
    "tm_none": "कोई नहीं",
    "tm_o_btn": "📝 एक बार का संदेश लिखें",
    "tm_once": "एक बार वाला",
    "too_long": "⚠️ बहुत लंबा (अधिकतम {n} अक्षर)।",
    "top_expired": "समाप्त",
    "top_forever": "चालू, कोई समाप्ति नहीं",
    "top_none": "कोई नहीं",
    "top_off": "बंद",
    "top_until": "{x} तक चालू",
    "tp_ask": "📝 अपनी पोस्ट के ऊपर दिखाने वाला संदेश भेजें (फ़ॉर्मेटिंग चलेगी)।",
    "tp_dur": "⏳ यह कितने समय तक ऊपर रहे?",
    "tp_pick": "📣 टॉप मैसेज के लिए चैनल चुनें:",
    "tp_title": "📣 <b>टॉप मैसेज</b> — {ch}\nस्थिति: {status}\n\nयह टेक्स्ट आपकी लिंक पोस्ट और नई पोस्ट के सबसे ऊपर लगता है। चालू करने के लिए संदेश टैप करें; ✅ चालू वाले पर होता है।",
    "tz_ask": "✍️ अपना ऑफ़सेट भेजें, जैसे <code>+5:45</code> या <code>-3</code>",
    "tz_bad": "ऐसे लिखें: +5:30",
    "tz_other": "✍️ अन्य",
    "tz_title": "🕒 अपना टाइमज़ोन चुनें",
    "u_day": "दिन",
    "u_hour": "घंटे",
    "u_min": "मिनट",
    "w_day": "दिन",
    "w_hour": "घंटे",
    "w_min": "मिनट"
}

NE = {
    "ask_buttons": "🔘 बटन पठाउनुहोस्, प्रत्येक लाइनमा एउटा पङ्क्ति:\n<code>नाम - https://link.com</code>\nएउटै पङ्क्तिमा धेरै: <code>A - url | B - url</code>\n\nहटाउन <code>clear</code> पठाउनुहोस्।",
    "ask_caption": "✏️ नयाँ क्याप्सन पठाउनुहोस् (फर्म्याटिङ चल्छ)। खाली गर्न <code>clear</code> पठाउनुहोस्।",
    "ask_channel": "➕ बटलाई आफ्नो च्यानलमा एडमिन बनाउनुहोस् (पोस्ट गर्ने अनुमतिसहित), त्यसपछि च्यानलको @username / ID पठाउनुहोस् वा त्यसबाट कुनै सन्देश फरवार्ड गर्नुहोस्।",
    "ask_content": "📝 अब पोस्ट पठाउनुहोस्: टेक्स्ट, फोटो, भिडियो, डकुमेन्ट, अडियो वा GIF।\n\nफर्म्याटिङ चल्छ।",
    "ask_repeat": "🔁 दोहोर्‍याउने?",
    "ask_time": "⏰ समय पठाउनुहोस् (तपाईंको समय क्षेत्र: UTC{tz})।\nउदाहरण: <code>18:30</code> • <code>2026-12-01 09:00</code> • <code>+30m</code> • <code>+2h</code>",
    "b_add": "➕ थप्नुहोस्",
    "b_addmsg": "➕ सन्देश थप्नुहोस्",
    "b_admin": "🛠 एडमिन",
    "b_all": "सबै",
    "b_autotitle": "🔎 अटो-शीर्षक: {s}",
    "b_back": "⬅️ पछाडि",
    "b_buttons": "🔘 बटन",
    "b_cancel": "❌ रद्द गर्नुहोस्",
    "b_caption": "✏️ क्याप्सन",
    "b_change": "✏️ बदल्नुहोस्",
    "b_channels": "📢 च्यानल",
    "b_chsel": "📢 च्यानल ({n})",
    "b_clear": "🧹 खाली गर्नुहोस्",
    "b_contact": "📩 सम्पर्क",
    "b_customtext": "✍️ आफ्नै टेक्स्ट",
    "b_day": "📅 दिन",
    "b_delete": "🗑 हटाउनुहोस्",
    "b_done": "✅ सकियो",
    "b_duration": "⏳ अवधि",
    "b_edit": "✏️ लिंक सम्पादन",
    "b_forever": "♾ मैले नहटाउञ्जेल",
    "b_fresh": "🆕 नयाँ",
    "b_hide": "🚫 लुकाउनुहोस्",
    "b_hist": "🕘 इतिहास",
    "b_hour": "🕐 घण्टा",
    "b_lang": "🌐 भाषा",
    "b_linkpost": "🔗 लिंक पोस्ट",
    "b_menu": "🏠 मेनु",
    "b_min": "⏱ मिनेट",
    "b_new": "📝 नयाँ पोस्ट",
    "b_no": "होइन, अहिलेका लागि",
    "b_none": "🚫 कुनै होइन",
    "b_olabel": "🏷 Ours टेक्स्ट",
    "b_one": "📦 सबै एउटैमा",
    "b_open": "📂 खोल्नुहोस्",
    "b_ours": "🔗 Ours लिंक",
    "b_queue": "⏰ लाइन",
    "b_remove": "🗑 हटाउनुहोस्",
    "b_rename": "✏️ नाम फेर्नुहोस्",
    "b_resume": "▶️ जारी राख्नुहोस्",
    "b_rm_no": "❌ होइन",
    "b_rm_yes": "🗑 हो, हटाउनुहोस्",
    "b_same": "↩️ पहिलेकै: @{x}",
    "b_saveonly": "💾 सेभ मात्र (चालू नगर्ने)",
    "b_sched": "⏰ सेड्युल",
    "b_send": "🚀 अहिले पठाउनुहोस्",
    "b_sep": "✂️ छुट्टाछुट्टै ({n} पोस्ट)",
    "b_settings": "⚙️ सेटिङ",
    "b_tags": "🏷 ह्यासट्याग",
    "b_tags_toggle": "🔘 ह्यासट्याग: {s}",
    "b_top": "📣 टप सन्देश",
    "b_top_toggle": "📣 टप: {s}",
    "b_tz": "🕒 समय क्षेत्र",
    "b_yes": "✅ हो, सेभ गर्नुहोस्",
    "bad_buttons": "❌ गलत ढाँचा। फेरि प्रयास गर्नुहोस्।",
    "bad_time": "❌ गलत समय।",
    "ch_card": "📢 <b>{title}</b>\n🆔 <code>{id}</code>\n\n💎 Ours: {ours}\n🏷 टेक्स्ट: {label}\n📩 सम्पर्क: {contact}\n📣 टप सन्देश: {top}",
    "ch_fail": "❌ जोड्न सकिएन: {why}",
    "ch_list2": "📢 <b>तपाईंका च्यानलहरू</b> ({n})",
    "ch_none": "तपाईंले अहिलेसम्म कुनै च्यानल जोड्नुभएको छैन।",
    "ch_ok": "✅ च्यानल <b>{title}</b> जोडियो।",
    "ch_rm_q": "🗑 यो च्यानल बटबाट हटाउने? (टेलिग्रामबाट केही मेटिँदैन।)",
    "choose_lang": "🌐 आफ्नो भाषा छान्नुहोस्",
    "deleted": "🗑 डिलिट भयो।",
    "empty_post": "⚠️ पोस्ट खाली छ।",
    "expired": "⚠️ सेसन सकियो। फेरि सुरु गर्नुहोस्।",
    "hist_empty": "📭 अहिलेसम्म कुनै पोस्ट छैन।",
    "hist_title": "🕘 <b>हालका पोस्टहरू</b>",
    "intro": "🤖 <b>Post Maker Bot</b>\nतपाईंको प्रिमियम च्यानल पोस्ट स्टुडियो।\n\n✨ <b>मुख्य सुविधाहरू</b>\n📝 पोस्ट स्टुडियो — लाइभ प्रिभ्यू, शैली, बटन\n⏰ स्मार्ट सेड्युलर — दैनिक र साप्ताहिक पोस्ट\n🔗 लिंक पोस्ट — प्रिमियम लिंक ढाँचा\n📋 22 वटा तयार टेम्प्लेट\n📢 एउटै ट्यापमा धेरै च्यानलमा पोस्ट\n🏷 ट्याग • 🌐 English / हिन्दी / नेपाली\n\n👇 सुरु गर्न विकल्प छान्नुहोस्",
    "lp_ask_contact": "📩 देखाउन सम्पर्क युजरनेम पठाउनुहोस्, जस्तै <code>@EasyConnectsBot</code>।",
    "lp_ask_label": "🏷 लिंकअघि देखिने लेबल पठाउनुहोस्, जस्तै <code>𝗢ᴜʀ'ꜱ</code> वा <code>Join Us</code>।\nपूर्वनिर्धारितका लागि <code>clear</code> पठाउनुहोस्।",
    "lp_ask_links": "📥 आफ्ना लिंकहरू (अधिकतम {max}) एउटै सन्देशमा पठाउनुहोस्।\nचाहेमा लिंकअघि शीर्षक लेख्नुहोस्:\n<code>Episode 1 https://t.me/...</code>",
    "lp_ask_ours": "💎 <b>हाम्रो च्यानलको लिंक</b> पठाउनुहोस् (https://… वा t.me/…)।",
    "lp_bad_link": "❌ सही लिंक पठाउनुहोस् (https://… वा t.me/…)।",
    "lp_bad_user": "❌ सही युजरनेम पठाउनुहोस् (अक्षर, अंक, _)।",
    "lp_done": "✅ लिंक पोस्ट पठाइयो: {ok}/{n}।",
    "lp_drip_ok": "✅ {n} पोस्ट सेड्युल भए, प्रत्येक {m} मा एउटा। ⏰ लाइन हेर्नुहोस्।",
    "lp_dupes": "🧹 {d} वटा दोहोरिएका लिंक हटाइए।",
    "lp_edit_title": "✏️ सम्पादन गर्न लिंक छान्नुहोस्:",
    "lp_every_bad": "❌ पूर्ण संख्या पठाउनुहोस् (जम्मा अधिकतम 30 दिन)।",
    "lp_found": "✅ <b>{n}</b> वटा लिंक भेटिए।\n\nप्रत्येक लिंकको छुट्टै पोस्ट बनाऊँ?",
    "lp_label_title": "🏷 लिंकअघि देखिने टेक्स्ट छान्नुहोस् (यो च्यानलका लागि सेभ हुन्छ):",
    "lp_none": "❌ कुनै लिंक भेटिएन। फेरि पठाउनुहोस्।",
    "lp_num": "🔢 प्रत्येक कति {unit}मा एउटा पोस्ट?\nसंख्या छान्नुहोस् वा ✍️ अन्य थिच्नुहोस्।",
    "lp_pick_ch": "📢 कुन च्यानलमा पोस्ट गर्ने?",
    "lp_ready2": "✅ <b>{ch}</b> का लागि <b>{n}</b> पोस्ट तयार (माथि प्रिभ्यू)।",
    "lp_rename_ask": "✏️ नयाँ शीर्षक पठाउनुहोस् (वा <code>clear</code>)।",
    "lp_setup": "🆕 <b>{title}</b> अहिलेसम्म सेट गरिएको छैन।\nविवरण एक पटक सेभ गरौँ — फेरि सोधिने छैन।",
    "lp_titles": "🔎 च्यानलका नाम पढ्दैछु…",
    "lp_tm_title": "📣 यो ब्याचका लागि टप सन्देश:",
    "lp_topline": "📣 टप सन्देश: {m}",
    "maint": "🛠 बट अहिले मर्मतमा छ।",
    "menu_title": "🏠 <b>मुख्य मेनु</b>",
    "no_channel": "⚠️ पहिले च्यानल थप्नुहोस् (📢 च्यानल)।",
    "posted": "✅ {ok} च्यानलमा पोस्ट भयो। असफल: {bad}",
    "queue_empty": "📭 तपाईंको लाइन खाली छ।",
    "queue_title": "⏰ <b>तपाईंका सेड्युल पोस्टहरू</b>",
    "rep_daily": "दैनिक",
    "rep_none": "एक पटक",
    "rep_weekly": "साप्ताहिक",
    "resume_q": "📝 तपाईंको अधुरो ड्राफ्ट छ। जारी राख्ने?",
    "rk_ready": "⌨️ द्रुत बटनहरू तल तयार छन् 👇",
    "sched_done": "⏰ सेड्युल पोस्ट पठाइयो: {ok} सफल, {bad} असफल।",
    "scheduled": "✅ {when} का लागि सेड्युल भयो ({rep})।",
    "sel_ch": "📢 च्यानल छान्नुहोस्:",
    "sending": "⏳ पठाइँदैछ...",
    "set_title": "⚙️ <b>सेटिङ</b>\n🌐 भाषा: {lang}\n🕒 समय क्षेत्र: UTC{tz}\n🏷 ह्यासट्याग: {tags}\n🔎 अटो-शीर्षक: {at}",
    "studio": "🎛 <b>नयाँ पोस्ट</b>\nप्रकार: {type} • बटन: {btn}\nच्यानल: {chs}\nटप सन्देश: {top}",
    "tags_ask": "✏️ आफ्ना ट्यागहरू पठाउनुहोस्, जस्तै <code>#mychannel #deals</code>",
    "tags_title": "🏷 <b>ह्यासट्याग</b>\nहरेक पोस्टको तल थपिन्छ।\nहाल: {sel}",
    "tm_a_btn": "✅ सेभ गरिएको प्रयोग गर्नुहोस्",
    "tm_auto": "सेभ गरिएको (सक्रिय भए)",
    "tm_n_btn": "🚫 यसपटक नराख्ने",
    "tm_none": "छैन",
    "tm_o_btn": "📝 एक पटकको सन्देश लेख्नुहोस्",
    "tm_once": "एक पटकको",
    "too_long": "⚠️ धेरै लामो (अधिकतम {n} अक्षर)।",
    "top_expired": "म्याद सकियो",
    "top_forever": "सक्रिय, म्याद छैन",
    "top_none": "छैन",
    "top_off": "बन्द",
    "top_until": "{x} सम्म सक्रिय",
    "tp_ask": "📝 आफ्ना पोस्टको माथि देखाउने सन्देश पठाउनुहोस् (फर्म्याटिङ चल्छ)।",
    "tp_dur": "⏳ यो कति समयसम्म माथि रहोस्?",
    "tp_pick": "📣 टप सन्देशका लागि च्यानल छान्नुहोस्:",
    "tp_title": "📣 <b>टप सन्देश</b> — {ch}\nअवस्था: {status}\n\nयो टेक्स्ट तपाईंका लिंक पोस्ट र नयाँ पोस्टको सबैभन्दा माथि राखिन्छ। चलाउन सन्देश ट्याप गर्नुहोस्; ✅ ले सक्रियलाई जनाउँछ।",
    "tz_ask": "✍️ आफ्नो अफसेट पठाउनुहोस्, जस्तै <code>+5:45</code> वा <code>-3</code>",
    "tz_bad": "यसरी लेख्नुहोस्: +5:45",
    "tz_other": "✍️ अन्य",
    "tz_title": "🕒 आफ्नो समय क्षेत्र छान्नुहोस्",
    "u_day": "दिन",
    "u_hour": "घण्टा",
    "u_min": "मिनेट",
    "w_day": "दिन",
    "w_hour": "घण्टा",
    "w_min": "मिनेट"
}

LANGS = {"en": {"name": "English 🇬🇧", "s": EN}, "hi": {"name": "हिन्दी 🇮🇳", "s": HI}, "ne": {"name": "नेपाली 🇳🇵", "s": NE}}


def t(u, key, **kw):
    code = (u or {}).get("lang") or "en"
    s = LANGS.get(code, LANGS["en"])["s"].get(key) or EN.get(key, key)
    if not kw:
        return s
    try:
        return s.format(**kw)
    except Exception:
        try:
            return EN.get(key, key).format(**kw)
        except Exception:
            return s


# ───────────────────────── HELPERS ─────────────────────────
def kb(*rows):
    out_ = []
    for r_ in rows:
        if not r_:
            continue
        out_.append([InlineKeyboardButton(text=x[0], url=x[1]) if x[1].startswith(("http://", "https://", "tg://"))
                     else InlineKeyboardButton(text=x[0], callback_data=x[1]) for x in r_])
    return InlineKeyboardMarkup(inline_keyboard=out_)


class Fake:
    """Lets bottom-keyboard presses and typed answers reuse the inline-button screens."""
    fake = True

    def __init__(self, m, data=""):
        self.from_user, self.message, self.data = m.from_user, m, data

    async def answer(self, *a, **k):
        return None


async def out(ev, text, markup=None):
    if getattr(ev, "fake", False):
        return await ev.message.answer(text, reply_markup=markup)
    if isinstance(ev, CallbackQuery):
        try:
            return await ev.message.edit_text(text, reply_markup=markup)
        except TelegramAPIError:
            return await ev.message.answer(text, reply_markup=markup)
    return await ev.answer(text, reply_markup=markup)


async def kill(chat, mid):
    try:
        await bot.delete_message(chat, mid)
    except Exception:
        pass


def back_kb(u, to="menu"):
    return kb([(t(u, "b_back"), to)])


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def fmt_tz(mins):
    return f"{'-' if mins < 0 else '+'}{abs(mins) // 60}:{abs(mins) % 60:02d}"


def parse_tz(s):
    m = re.fullmatch(r"([+-]?)(\d{1,2})(?::(\d{2})|\.(\d+))?", s.strip())
    if not m:
        return None
    mi = int(m[3]) if m[3] else (round(float("0." + m[4]) * 60) if m[4] else 0)
    v = int(m[2]) * 60 + mi
    v = -v if m[1] == "-" else v
    return v if -720 <= v <= 840 else None


def fmt_when(ts, tz=0):
    return (datetime.fromtimestamp(ts, timezone.utc) + timedelta(minutes=tz)).strftime("%d %b %Y %H:%M")


def parse_when(txt, tzmin):
    txt = txt.strip()
    now = time.time()
    m = re.fullmatch(r"\+(\d+)([mhd])", txt.lower())
    if m:
        return now + int(m[1]) * {"m": 60, "h": 3600, "d": 86400}[m[2]]
    loc = utcnow() + timedelta(minutes=tzmin)
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", txt)
    if m:
        dt = loc.replace(hour=int(m[1]), minute=int(m[2]), second=0, microsecond=0)
        if dt <= loc:
            dt += timedelta(days=1)
    else:
        dt = datetime.strptime(txt, "%Y-%m-%d %H:%M")
    ts = (dt - timedelta(minutes=tzmin)).replace(tzinfo=timezone.utc).timestamp()
    return ts if ts > now + 20 else None


def fmt_every(u, mins):
    if mins % 1440 == 0:
        return f"{mins // 1440} {t(u, 'u_day')}"
    if mins % 60 == 0:
        return f"{mins // 60} {t(u, 'u_hour')}"
    return f"{mins} {t(u, 'u_min')}"


def strip_tags(s):
    return re.sub(r"</?(b|i|u|s|tg-spoiler|blockquote|code|pre|a|strong|em|ins|del)(\s[^>]*)?>", "", s or "")


def short(link, n=24):
    return re.sub(r"^https?://", "", link)[:n]


def snippet(html_, n=28):
    return (re.sub(r"\s+", " ", strip_tags(html_)).strip()[:n]) or "…"


# ───────────────────────── USERS ─────────────────────────
UC = {}   # user cache
DR = {}   # draft cache


async def get_user(tu):
    c = UC.get(tu.id)
    if c and c[0] > time.time():
        return c[1]
    u = await db.users.find_one({"_id": tu.id})
    if not u:
        u = {"_id": tu.id, "name": tu.full_name, "un": tu.username, "lang": None, "tz": 330, "channels": [],
             "total": 0, "joined": time.time(), "seen": time.time()}
        await db.users.insert_one(u)
        bg(log(f"🆕 New user: {esc(tu.full_name)} (<code>{tu.id}</code>)"))
    UC[tu.id] = (time.time() + 60, u)
    return u


async def uset(u, **f):
    u.update(f)
    await db.users.update_one({"_id": u["_id"]}, {"$set": f})


def get_ch(u, cid):
    return next((c for c in u["channels"] if c["id"] == cid), None)


async def upd_ch(u, cid, fn):
    chans = copy.deepcopy(u["channels"])
    for ch in chans:
        if ch["id"] == cid:
            fn(ch)
    await uset(u, channels=chans)


async def set_lp(u, cid, **kw):
    await upd_ch(u, cid, lambda ch: ch.setdefault("lp", {}).update(kw))


# ───────────────────────── DRAFTS ─────────────────────────
async def dget(uid):
    d = DR.get(uid)
    if d is None:
        d = await db.drafts.find_one({"_id": uid})
        if d:
            DR[uid] = d
    return d


async def dset(uid, d):
    d["_id"] = uid
    DR[uid] = d
    await db.drafts.replace_one({"_id": uid}, d, upsert=True)


async def ddel(uid):
    DR.pop(uid, None)
    await db.drafts.delete_one({"_id": uid})


# ───────────────────────── SENDING ─────────────────────────
MEDIA = {"photo": ("send_photo", "photo"), "video": ("send_video", "video"), "document": ("send_document", "document"),
         "audio": ("send_audio", "audio"), "voice": ("send_voice", "voice"), "animation": ("send_animation", "animation")}


def extract(m):
    if m.photo: return "photo", m.photo[-1].file_id
    if m.video: return "video", m.video.file_id
    if m.animation: return "animation", m.animation.file_id
    if m.document: return "document", m.document.file_id
    if m.audio: return "audio", m.audio.file_id
    if m.voice: return "voice", m.voice.file_id
    if m.text: return "text", None
    return None, None


async def call(fn, *a, **k):
    try:
        return await fn(*a, **k)
    except TelegramRetryAfter as e:
        await asyncio.sleep(e.retry_after + 1)
        return await fn(*a, **k)


def btn_markup(buttons):
    if not buttons:
        return None
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=a, url=b) for a, b in row] for row in buttons])


def parse_buttons(txt):
    rows = []
    for line in txt.splitlines():
        row = []
        for part in line.split("|"):
            if not part.strip():
                continue
            if " - " not in part:
                raise ValueError
            a, b = part.rsplit(" - ", 1)
            a, b = a.strip(), b.strip()
            if b.startswith("t.me/"):
                b = "https://" + b
            if not a or not re.match(r"(https?://|tg://)", b):
                raise ValueError
            row.append([a[:60], b])
        if row:
            rows.append(row[:4])
    return rows


async def send_post(chat_id, d, footer=""):
    text = (d.get("text") or "") + footer
    mk = btn_markup(d.get("buttons"))
    if d["type"] == "text":
        return await call(bot.send_message, chat_id, text or "\u200b", reply_markup=mk)
    meth, arg = MEDIA[d["type"]]
    return await call(getattr(bot, meth), chat_id, **{arg: d["file"]}, caption=text or None, reply_markup=mk)


def tagline(u):
    return u.get("hashtags", "") if u.get("hashtags_on") and u.get("hashtags") else ""


def with_footer(u):
    tg = tagline(u)
    return f"\n\n{tg}" if tg else ""


def too_long(typ, text, u):
    return len(text) + len(with_footer(u)) > (4096 if typ == "text" else 1024)


def active_top(ch):
    """The Top message currently running on this channel (HTML), or ''."""
    tp = ch.get("top") or {}
    if not tp.get("on") or not tp.get("id"):
        return ""
    if tp.get("until") and tp["until"] <= time.time():
        return ""
    m = next((x for x in ch.get("tops", []) if x["id"] == tp["id"]), None)
    return m["html"] if m else ""


def top_status(u, ch):
    tp = ch.get("top") or {}
    if not tp.get("id") or not any(x["id"] == tp["id"] for x in ch.get("tops", [])):
        return t(u, "top_none")
    if tp.get("until") and tp["until"] <= time.time():
        return t(u, "top_expired")
    if not tp.get("on"):
        return t(u, "top_off")
    return t(u, "top_until", x=fmt_when(tp["until"], u.get("tz", 330))) if tp.get("until") else t(u, "top_forever")


def compose(top, base):
    return f"{top}\n\n{base}" if top and base else (top or base)


async def publish(u, d, chs, texts=None, record=False):
    """Send one post to several channels. texts = {channel_id: final_text} overrides d['text']."""
    async def one(ch):
        try:
            dd = {**d, "text": (texts or {}).get(ch["id"], d.get("text", ""))}
            m = await send_post(ch["id"], dd, with_footer(u))
            return ch, m.message_id, None
        except Exception as e:
            return ch, None, str(e)[:100]
    res = await asyncio.gather(*[one(c) for c in chs])
    ok = [(c, mid) for c, mid, e in res if mid]
    bad = [(c, e) for c, mid, e in res if not mid]
    if ok and record:
        await db.posts.insert_one({"_id": secrets.token_hex(4), "uid": u["_id"], "ts": time.time(),
                                   "d": {k: d.get(k) for k in ("type", "file", "text", "buttons")},
                                   "res": [{"id": c["id"], "title": c["title"], "mid": mid} for c, mid in ok]})
        if STORAGE:
            bg(backup_msg(ok[0][0]["id"], ok[0][1]))
    return ok, bad


async def backup_msg(chat_id, mid):
    try:
        await bot.copy_message(STORAGE, chat_id, mid)
    except Exception:
        pass


# ───────────────────────── STATES / ROUTERS ─────────────────────────
class St(StatesGroup):
    content = State(); caption = State(); buttons = State(); sched = State()
    chadd = State(); lp_links = State(); lp_ours = State(); lp_label = State(); lp_contact = State()
    lp_rename = State(); lp_every = State(); lp_once = State(); tp_text = State()
    tzother = State(); hashtags = State()


class AS(StatesGroup):
    input = State()


r = Router()
admin_r = Router()


async def _adm(ev):
    return bool(ev.from_user) and is_admin(ev.from_user.id)

admin_r.message.filter(_adm)
admin_r.callback_query.filter(_adm)

# ───────────────────────── GUARD (private access, flood, maintenance) ─────────────────────────
hits = defaultdict(lambda: deque(maxlen=12))
muted = {}
req_ts = {}


async def request_access(tu):
    now = time.time()
    if req_ts.get(tu.id, 0) > now - 600:
        return
    req_ts[tu.id] = now
    txt = f"🔑 <b>Access request</b>\n👤 {esc(tu.full_name)} @{esc(tu.username or '-')}\n🆔 <code>{tu.id}</code>"
    try:
        await bot.send_message(OWNER, txt, reply_markup=kb([("✅ Allow", f"ad:acok:{tu.id}"), ("❌ Deny", f"ad:acno:{tu.id}")]))
    except TelegramAPIError:
        pass


class Guard(BaseMiddleware):
    async def __call__(self, handler, event, data):
        tu = event.from_user
        if not tu or tu.is_bot:
            return
        chat = event.chat if isinstance(event, Message) else (event.message.chat if event.message else None)
        if chat is None or chat.type != "private":
            return
        now = time.time()
        if muted.get(tu.id, 0) > now:
            return
        dq = hits[tu.id]
        dq.append(now)
        if len(dq) >= 10 and now - dq[0] < 4:
            muted[tu.id] = now + 20
            return
        if not (is_admin(tu.id) or tu.id in CFG.get("allowed", [])):
            if isinstance(event, CallbackQuery) and event.data == "req":
                await request_access(tu)
                return await event.answer("✅ Request sent. Please wait for approval.", show_alert=True)
            if isinstance(event, Message):
                return await event.answer("🔒 <b>Private bot</b>\nThis bot is for personal use only.\nTap below to ask the owner for access.",
                                          reply_markup=kb([("🔑 Request access", "req")]))
            return await event.answer("🔒 Private bot", show_alert=True)
        u = await get_user(tu)
        data["u"] = u
        if now - u.get("seen", 0) > 300:
            u["seen"] = now
            bg(db.users.update_one({"_id": u["_id"]}, {"$set": {"seen": now}}))
        if CFG["maintenance"] and not is_admin(tu.id):
            txt = CFG.get("maint_msg") or t(u, "maint")
            if isinstance(event, Message):
                await event.answer(txt)
            else:
                await event.answer(txt, show_alert=True)
            return
        return await handler(event, data)


# ───────────────────────── MENU / START / INTRO ─────────────────────────
def main_kb(u):
    rows = [[(t(u, "b_linkpost"), "lp"), (t(u, "b_new"), "np")],
            [(t(u, "b_top"), "tp:l"), (t(u, "b_channels"), "chs")],
            [(t(u, "b_queue"), "queue"), (t(u, "b_hist"), "hist")],
            [(t(u, "b_settings"), "set")] + ([(t(u, "b_admin"), "ad:home")] if is_admin(u["_id"]) else [])]
    return kb(*rows)


def rk_kb(u):
    """Persistent bottom keyboard with the major buttons."""
    rows = [[KeyboardButton(text=t(u, "b_linkpost")), KeyboardButton(text=t(u, "b_new"))],
            [KeyboardButton(text=t(u, "b_top")), KeyboardButton(text=t(u, "b_channels"))],
            [KeyboardButton(text=t(u, "b_menu")), KeyboardButton(text=t(u, "b_settings"))]]
    if is_admin(u["_id"]):
        rows.append([KeyboardButton(text=t(u, "b_admin"))])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True, is_persistent=True)


async def show_menu(ev, u):
    await out(ev, t(u, "menu_title"), main_kb(u))


async def send_intro(uid, u, with_rk=True):
    text = CFG.get("intro") or t(u, "intro")
    sent = None
    if CFG.get("banner"):
        try:
            sent = await bot.send_photo(uid, CFG["banner"], caption=text[:1024], reply_markup=main_kb(u))
        except TelegramAPIError:
            pass
    if sent is None:
        sent = await bot.send_message(uid, text, reply_markup=main_kb(u))
    if with_rk:
        await bot.send_message(uid, t(u, "rk_ready"), reply_markup=rk_kb(u))
    return sent


async def begin(uid, u, state):
    """Intro for everyone; the very first time, ask the owner for the banner image."""
    if is_admin(uid) and not CFG.get("banner") and not CFG.get("banner_skip"):
        await state.set_state(AS.input)
        await state.update_data(act="banner_first")
        return await bot.send_message(uid, "🖼 <b>Welcome!</b>\n\nSend the <b>banner image</b> for the bot introduction.\nIt is shown with the intro message on every /start.",
                                      reply_markup=kb([("⏭ Skip for now", "ad:bskip")]))
    await send_intro(uid, u)


def lang_kb():
    items = [(v["name"], f"lang:{k}") for k, v in LANGS.items()]
    return kb(*[items[i:i + 2] for i in range(0, len(items), 2)])


@r.message(CommandStart())
async def start(m: Message, u: dict, state: FSMContext):
    await state.clear()
    if m.from_user.full_name != u.get("name"):
        await uset(u, name=m.from_user.full_name, un=m.from_user.username)
    if not u.get("lang"):
        return await m.answer(t(u, "choose_lang"), reply_markup=lang_kb())
    await begin(m.from_user.id, u, state)


RK_ACTIONS = {"b_linkpost": "lp", "b_new": "np", "b_top": "tp", "b_channels": "chs",
              "b_menu": "menu", "b_settings": "set", "b_admin": "ad"}


def rk_map():
    mp = {}
    for v in LANGS.values():
        for key, act in RK_ACTIONS.items():
            lab = v["s"].get(key) or EN.get(key)
            if lab:
                mp.setdefault(lab, act)
    return mp


async def rk_filter(m: Message):
    act = rk_map().get((m.text or "").strip())
    return {"rk_act": act} if act else False


@r.message(rk_filter)
async def rk_handler(m: Message, u: dict, state: FSMContext, rk_act: str):
    await state.clear()
    fk = Fake(m, rk_act)
    if rk_act == "lp":
        return await lp_open(fk, u, state)
    if rk_act == "np":
        return await np_open(fk, u, state)
    if rk_act == "tp":
        return await tp_entry(fk, u)
    if rk_act == "chs":
        return await chs_screen(fk, u)
    if rk_act == "set":
        return await settings_screen(fk, u)
    if rk_act == "ad" and is_admin(u["_id"]):
        return await out(fk, "🛠 <b>Admin</b>", admin_kb())
    return await show_menu(m, u)


@r.callback_query(F.data == "menu")
async def menu_cb(c: CallbackQuery, u: dict, state: FSMContext):
    await c.answer()
    await state.clear()
    await show_menu(c, u)


# ───────────────────────── SETTINGS (language, timezone, hashtags, auto-title) ─────────────────────────
async def settings_screen(ev, u):
    tags = esc(u.get("hashtags") or "—") + (" ✅" if u.get("hashtags_on") and u.get("hashtags") else "")
    await out(ev, t(u, "set_title", lang=LANGS.get(u.get("lang") or "en", LANGS["en"])["name"], tz=fmt_tz(u.get("tz", 330)), tags=tags,
                    at="ON" if u.get("autotitle") else "OFF"),
              kb([(t(u, "b_lang"), "set:lang"), (t(u, "b_tz"), "set:tz")],
                 [(t(u, "b_tags"), "set:tags"), (t(u, "b_autotitle", s="ON" if u.get("autotitle") else "OFF"), "set:at")],
                 [(t(u, "b_back"), "menu")]))


TZS = [("🇳🇵 +5:45", 345), ("🇮🇳 +5:30", 330), ("🇧🇩 +6:00", 360), ("🇵🇰 +5:00", 300), ("🇦🇪 +4:00", 240), ("🇸🇦 +3:00", 180),
       ("🇬🇧 0:00", 0), ("🇪🇺 +1:00", 60), ("🇨🇳 +8:00", 480), ("🇯🇵 +9:00", 540), ("🇺🇸 -5:00", -300), ("🇺🇸 -8:00", -480)]


async def tags_screen(ev, u):
    await out(ev, t(u, "tags_title", sel=esc(u.get("hashtags") or "—")),
              kb([(t(u, "b_change"), "set:te"), (t(u, "b_tags_toggle", s="ON" if u.get("hashtags_on") else "OFF"), "set:tt")],
                 [(t(u, "b_clear"), "set:tc"), (t(u, "b_back"), "set")]))


@r.callback_query(F.data == "set")
@r.callback_query(F.data.startswith("set:"))
async def set_cb(c: CallbackQuery, u: dict, state: FSMContext):
    await c.answer()
    await state.clear()
    a = c.data[4:]
    if a == "lang":
        return await out(c, t(u, "choose_lang"), lang_kb())
    if a == "tz":
        items = [(n, f"tz:{v}") for n, v in TZS]
        rows = [items[i:i + 3] for i in range(0, len(items), 3)] + [[(t(u, "tz_other"), "tz:o")], [(t(u, "b_back"), "set")]]
        return await out(c, t(u, "tz_title") + f"\n<code>UTC{fmt_tz(u.get('tz', 330))}</code>", kb(*rows))
    if a == "at":
        await uset(u, autotitle=not u.get("autotitle"))
    elif a == "tags":
        return await tags_screen(c, u)
    elif a == "te":
        await state.set_state(St.hashtags)
        return await out(c, t(u, "tags_ask"), back_kb(u, "set:tags"))
    elif a == "tt":
        await uset(u, hashtags_on=not u.get("hashtags_on"))
        return await tags_screen(c, u)
    elif a == "tc":
        await uset(u, hashtags="", hashtags_on=False)
        return await tags_screen(c, u)
    await settings_screen(c, u)


@r.callback_query(F.data.startswith("lang:"))
async def lang_set(c: CallbackQuery, u: dict, state: FSMContext):
    await c.answer()
    code = c.data[5:]
    if code not in LANGS:
        return
    first = not u.get("lang")
    f = {"lang": code}
    if not u.get("tz_set"):
        f["tz"] = {"ne": 345, "hi": 330}.get(code, u.get("tz", 330))
    await uset(u, **f)
    if first:
        await kill(c.from_user.id, c.message.message_id)
        return await begin(c.from_user.id, u, state)
    await settings_screen(c, u)
    await bot.send_message(c.from_user.id, t(u, "rk_ready"), reply_markup=rk_kb(u))


@r.callback_query(F.data.startswith("tz:"))
async def tz_pick(c: CallbackQuery, u: dict, state: FSMContext):
    await c.answer()
    v = c.data[3:]
    if v == "o":
        await state.set_state(St.tzother)
        return await out(c, t(u, "tz_ask"), back_kb(u, "set:tz"))
    await uset(u, tz=int(v), tz_set=True)
    await settings_screen(c, u)


@r.message(St.tzother, F.text)
async def tz_other(m: Message, u: dict, state: FSMContext):
    v = parse_tz(m.text)
    if v is None:
        return await m.answer(t(u, "tz_bad"))
    await uset(u, tz=v, tz_set=True)
    await state.clear()
    await settings_screen(m, u)


def clean_tags(txt):
    import unicodedata
    words = []
    for w in re.split(r"[\s,]+", txt):
        x = "".join(ch for ch in w.lstrip("#") if ch.isalnum() or ch == "_" or unicodedata.category(ch) in ("Mn", "Mc"))[:25]
        if x and "#" + x not in words:
            words.append("#" + x)
    return " ".join(words[:15])


@r.message(St.hashtags, F.text)
async def tags_set(m: Message, u: dict, state: FSMContext):
    tg = clean_tags(m.text)
    await uset(u, hashtags=tg, hashtags_on=bool(tg))
    await state.clear()
    await tags_screen(m, u)


# ───────────────────────── CHANNELS (+ saved Link Post details) ─────────────────────────
async def chs_screen(ev, u):
    rows = [[(f"📢 {ch['title'][:32]}", f"ch:v:{ch['id']}")] for ch in u["channels"]] + [[(t(u, "b_add"), "ch:add")], [(t(u, "b_back"), "menu")]]
    await out(ev, t(u, "ch_list2", n=len(u["channels"])) + ("" if u["channels"] else "\n\n" + t(u, "ch_none")), kb(*rows))


async def ch_card(ev, u, cid):
    ch = get_ch(u, cid)
    if not ch:
        return await chs_screen(ev, u)
    cfg = ch.get("lp") or {}
    await out(ev, t(u, "ch_card", title=esc(ch["title"]), id=cid, ours=esc(cfg.get("ours") or "—"),
                    label=esc(cfg.get("label") or DEFAULT_LABEL, quote=False),
                    contact=f"@{cfg['contact']}" if cfg.get("contact") else t(u, "top_none"), top=top_status(u, ch)),
              kb([(t(u, "b_ours"), f"ch:co:{cid}"), (t(u, "b_olabel"), f"ch:cl:{cid}")],
                 [(t(u, "b_contact"), f"ch:cc:{cid}"), (t(u, "b_top"), f"tp:c:{cid}")],
                 [(t(u, "b_remove"), f"ch:rm:{cid}"), (t(u, "b_back"), "chs")]))


@r.callback_query(F.data == "chs")
async def chs_cb(c: CallbackQuery, u: dict, state: FSMContext):
    await c.answer()
    await state.clear()
    await chs_screen(c, u)


@r.message(St.chadd)
async def chadd(m: Message, u: dict, state: FSMContext):
    fo = m.forward_origin
    try:
        if fo is not None and getattr(fo, "chat", None):
            ref = fo.chat.id
        elif m.text:
            x = m.text.strip()
            ref = int(x) if re.fullmatch(r"-?\d+", x) else (x if x.startswith("@") else "@" + x.split("/")[-1])
        else:
            raise ValueError("send @username or ID")
        chat = await bot.get_chat(ref)
        if chat.type not in ("channel", "supergroup"):
            raise ValueError("not a channel")
        me = await bot.get_chat_member(chat.id, BOT_ID)
        if me.status != "administrator" or getattr(me, "can_post_messages", None) is False:
            raise ValueError("bot must be admin with post permission")
        mem = await bot.get_chat_member(chat.id, u["_id"])
        if mem.status not in ("creator", "administrator"):
            raise ValueError("you are not an admin there")
        if get_ch(u, chat.id):
            raise ValueError("already linked")
    except Exception as e:
        return await m.answer(t(u, "ch_fail", why=esc(str(e))[:150]))
    await uset(u, channels=u["channels"] + [{"id": chat.id, "title": chat.title or str(chat.id)}])
    await state.clear()
    await m.answer(t(u, "ch_ok", title=esc(chat.title or "")), reply_markup=kb([(t(u, "b_open"), f"ch:v:{chat.id}")], [(t(u, "b_back"), "chs")]))


async def ch_after(ev, u, state, cid, nxt):
    """Details wizard (first Link Post to a channel): ours -> text -> contact -> done.
    Outside the wizard, just return to the channel card."""
    if not (await state.get_data()).get("wiz"):
        await state.set_state(None)
        return await ch_card(ev, u, cid)
    if nxt == "label":
        await state.set_state(None)
        return await label_screen(ev, u, cid)
    if nxt == "contact":
        return await ask_contact(ev, u, state, cid)
    await set_lp(u, cid, done=True)
    await state.update_data(wiz=False)
    await state.set_state(None)
    return await lp_continue(ev, u, state)


async def ask_ours(ev, u, state, cid, wiz, prefix=""):
    await state.set_state(St.lp_ours)
    await state.update_data(cid=cid, wiz=wiz)
    await out(ev, (prefix + "\n\n" if prefix else "") + t(u, "lp_ask_ours"),
              kb([(t(u, "b_none"), f"ch:cox:{cid}")], [(t(u, "b_back"), "menu" if wiz else f"ch:v:{cid}")]))


async def label_screen(ev, u, cid):
    items = [(lab, f"ch:cls:{cid}:{i}") for i, lab in enumerate(LABELS)]
    rows = [items[i:i + 2] for i in range(0, len(items), 2)] + [[(t(u, "b_customtext"), f"ch:clc:{cid}")], [(t(u, "b_back"), f"ch:v:{cid}")]]
    await out(ev, t(u, "lp_label_title"), kb(*rows))


async def ask_contact(ev, u, state, cid):
    await state.set_state(St.lp_contact)
    await state.update_data(cid=cid)
    rows = ([[(t(u, "b_same", x=u["last_contact"]), f"ch:ccs:{cid}")]] if u.get("last_contact") else []) + [[(t(u, "b_hide"), f"ch:ccx:{cid}")]]
    await out(ev, t(u, "lp_ask_contact"), kb(*rows))


@r.callback_query(F.data.startswith("ch:"))
async def ch_cb(c: CallbackQuery, u: dict, state: FSMContext):
    await c.answer()
    p = c.data.split(":")
    a = p[1]
    if a == "add":
        await state.set_state(St.chadd)
        return await out(c, t(u, "ask_channel"), back_kb(u, "chs"))
    cid = int(p[2]) if len(p) > 2 and re.fullmatch(r"-?\d+", p[2]) else None
    if cid is None:
        return
    if a == "v":
        await state.clear()
        return await ch_card(c, u, cid)
    if a == "rm":
        return await out(c, t(u, "ch_rm_q"), kb([(t(u, "b_rm_yes"), f"ch:rmy:{cid}")], [(t(u, "b_rm_no"), f"ch:v:{cid}")]))
    if a == "rmy":
        await uset(u, channels=[x for x in u["channels"] if x["id"] != cid])
        return await chs_screen(c, u)
    if a == "co":
        return await ask_ours(c, u, state, cid, False)
    if a == "cox":
        await set_lp(u, cid, ours="")
        return await ch_after(c, u, state, cid, "label")
    if a == "cl":
        await state.update_data(wiz=False)
        return await label_screen(c, u, cid)
    if a == "cls" and len(p) == 4 and p[3].isdigit() and int(p[3]) < len(LABELS):
        await set_lp(u, cid, label=LABELS[int(p[3])])
        return await ch_after(c, u, state, cid, "contact")
    if a == "clc":
        await state.set_state(St.lp_label)
        await state.update_data(cid=cid)
        return await out(c, t(u, "lp_ask_label"), back_kb(u, f"ch:cl:{cid}"))
    if a == "cc":
        await state.update_data(wiz=False)
        return await ask_contact(c, u, state, cid)
    if a in ("ccs", "ccx"):
        await set_lp(u, cid, contact=(u.get("last_contact", "") if a == "ccs" else ""))
        return await ch_after(c, u, state, cid, "done")


@r.message(St.lp_ours, F.text)
async def lp_ours(m: Message, u: dict, state: FSMContext):
    mm = URL_RE.search(m.text)
    if not mm:
        return await m.answer(t(u, "lp_bad_link"))
    cid = (await state.get_data()).get("cid")
    await set_lp(u, cid, ours=norm_url(mm.group(0)))
    await ch_after(m, u, state, cid, "label")


@r.message(St.lp_label, F.text)
async def lp_label_set(m: Message, u: dict, state: FSMContext):
    lab = m.text.strip()[:30]
    cid = (await state.get_data()).get("cid")
    await set_lp(u, cid, label=DEFAULT_LABEL if (not lab or lab.lower() == "clear") else lab)
    await ch_after(m, u, state, cid, "contact")


@r.message(St.lp_contact, F.text)
async def lp_contact(m: Message, u: dict, state: FSMContext):
    name = re.sub(r"^(https?://)?(t\.me/)?@?", "", m.text.strip(), flags=re.I)
    if not re.fullmatch(r"[A-Za-z0-9_]{3,32}", name):
        return await m.answer(t(u, "lp_bad_user"))
    cid = (await state.get_data()).get("cid")
    await set_lp(u, cid, contact=name)
    await uset(u, last_contact=name)
    await ch_after(m, u, state, cid, "done")


# ───────────────────────── TOP MESSAGE (cross-promo / custom caption on top) ─────────────────────────
DURS = (60, 360, 1440, 4320, 10080)


async def tp_entry(ev, u):
    if not u["channels"]:
        return await out(ev, t(u, "no_channel"), kb([(t(u, "b_channels"), "chs")], [(t(u, "b_back"), "menu")]))
    if len(u["channels"]) == 1:
        return await tp_screen(ev, u, u["channels"][0]["id"])
    rows = [[(f"📢 {ch['title'][:32]}", f"tp:c:{ch['id']}")] for ch in u["channels"]] + [[(t(u, "b_back"), "menu")]]
    await out(ev, t(u, "tp_pick"), kb(*rows))


async def tp_screen(ev, u, cid):
    ch = get_ch(u, cid)
    if not ch:
        return await tp_entry(ev, u)
    tops, tp = ch.get("tops", []), ch.get("top") or {}
    rows = [[(("✅ " if tp.get("id") == m["id"] else "▫️ ") + snippet(m["html"]), f"tp:a:{cid}:{m['id']}"), ("🗑", f"tp:x:{cid}:{m['id']}")] for m in tops]
    rows.append([(t(u, "b_addmsg"), f"tp:n:{cid}")])
    if tp.get("id") and any(m["id"] == tp["id"] for m in tops):
        rows.append([(t(u, "b_top_toggle", s="ON" if tp.get("on") else "OFF"), f"tp:t:{cid}"), (t(u, "b_duration"), f"tp:a:{cid}:{tp['id']}")])
    rows.append([(t(u, "b_back"), "tp:l" if len(u["channels"]) > 1 else "menu")])
    await out(ev, t(u, "tp_title", ch=esc(ch["title"]), status=top_status(u, ch)), kb(*rows))


async def tp_duration(ev, u, cid, tid, new=False):
    durs = [(fmt_every(u, mn), f"tp:d:{cid}:{tid}:{mn}") for mn in DURS]
    await out(ev, t(u, "tp_dur"), kb(durs[:3], durs[3:], [(t(u, "b_forever"), f"tp:d:{cid}:{tid}:0")],
                                     [(t(u, "b_saveonly") if new else t(u, "b_back"), f"tp:c:{cid}")]))


@r.callback_query(F.data.startswith("tp:"))
async def tp_cb(c: CallbackQuery, u: dict, state: FSMContext):
    await c.answer()
    await state.clear()
    p = c.data.split(":")
    a = p[1]
    if a == "l":
        return await tp_entry(c, u)
    cid = int(p[2]) if len(p) > 2 and re.fullmatch(r"-?\d+", p[2]) else None
    if cid is None or not get_ch(u, cid):
        return await tp_entry(c, u)
    if a == "c":
        return await tp_screen(c, u, cid)
    if a == "n":
        await state.set_state(St.tp_text)
        await state.update_data(cid=cid)
        return await out(c, t(u, "tp_ask"), back_kb(u, f"tp:c:{cid}"))
    tid = p[3] if len(p) > 3 else ""
    if a == "a":
        return await tp_duration(c, u, cid, tid)
    if a == "d" and len(p) == 5 and p[4].isdigit():
        mins = int(p[4])
        await upd_ch(u, cid, lambda ch: ch.update(top={"id": tid, "until": time.time() + mins * 60 if mins else 0, "on": True}))
        return await tp_screen(c, u, cid)
    if a == "x":
        def rm(ch):
            ch["tops"] = [x for x in ch.get("tops", []) if x["id"] != tid]
            if (ch.get("top") or {}).get("id") == tid:
                ch["top"] = {}
        await upd_ch(u, cid, rm)
        return await tp_screen(c, u, cid)
    if a == "t":
        await upd_ch(u, cid, lambda ch: ch.setdefault("top", {}).update(on=not (ch.get("top") or {}).get("on")))
        return await tp_screen(c, u, cid)


@r.message(St.tp_text)
async def tp_text(m: Message, u: dict, state: FSMContext):
    html_ = m.html_text if (m.text or m.caption) else ""
    if not html_.strip():
        return await m.answer(t(u, "tp_ask"))
    if len(html_) > 1000:
        return await m.answer(t(u, "too_long", n=1000))
    cid = (await state.get_data()).get("cid")
    tid = secrets.token_hex(3)
    await upd_ch(u, cid, lambda ch: ch.setdefault("tops", []).append({"id": tid, "html": html_}))
    await state.clear()
    await tp_duration(m, u, cid, tid, new=True)


# ───────────────────────── NEW POST ─────────────────────────
def sel_channels(u, d):
    ids = set(d.get("chs", []))
    chs = [c for c in u["channels"] if c["id"] in ids]
    if not chs and len(u["channels"]) == 1:
        chs = list(u["channels"])
    return chs


def final_text(ch, d):
    return compose(active_top(ch) if d.get("top", True) else "", d.get("text", ""))


async def np_open(ev, u, state):
    await state.clear()
    if not u["channels"]:
        return await out(ev, t(u, "no_channel"), kb([(t(u, "b_channels"), "chs")], [(t(u, "b_back"), "menu")]))
    if await dget(ev.from_user.id):
        return await out(ev, t(u, "resume_q"), kb([(t(u, "b_resume"), "st:resume"), (t(u, "b_fresh"), "st:fresh")], [(t(u, "b_back"), "menu")]))
    await state.set_state(St.content)
    await out(ev, t(u, "ask_content"), back_kb(u))


def studio_kb(u, d):
    return kb([(t(u, "b_caption"), "st:cap"), (t(u, "b_buttons"), "st:btn")],
              [(t(u, "b_chsel", n=len(sel_channels(u, d))), "st:ch"), (t(u, "b_top_toggle", s="ON" if d.get("top", True) else "OFF"), "st:top")],
              [(t(u, "b_send"), "st:now"), (t(u, "b_sched"), "st:sch")],
              [(t(u, "b_back"), "menu"), (t(u, "b_cancel"), "st:cancel")])


async def studio(u, uid):
    d = await dget(uid)
    for mid in d.get("msgs", []):
        await kill(uid, mid)
    chs, ids = sel_channels(u, d), []
    first_top = active_top(chs[0]) if chs and d.get("top", True) else ""
    try:
        pv = {**d, "text": compose(first_top, d.get("text", ""))}
        ids.append((await send_post(uid, pv, with_footer(u))).message_id)
    except TelegramAPIError as e:
        await bot.send_message(uid, "⚠️ " + esc(str(e))[:200])
    topv = "OFF" if not d.get("top", True) else ("ON" if first_top else t(u, "top_none"))
    info = await bot.send_message(uid, t(u, "studio", type=d["type"], btn=sum(len(x) for x in d.get("buttons") or []),
                                         chs=", ".join(esc(c["title"]) for c in chs) or "—", top=topv), reply_markup=studio_kb(u, d))
    ids.append(info.message_id)
    d["msgs"] = ids
    await dset(uid, d)


@r.callback_query(F.data == "np")
async def np_cb(c: CallbackQuery, u: dict, state: FSMContext):
    await c.answer()
    await np_open(c, u, state)


@r.message(St.content)
async def got_content(m: Message, u: dict, state: FSMContext):
    typ, fid = extract(m)
    text = m.html_text if (m.text or m.caption) else ""
    if not typ or (typ == "text" and not text.strip()):
        return await m.answer(t(u, "empty_post"))
    old = await dget(m.from_user.id) or {}
    await dset(m.from_user.id, {"type": typ, "file": fid, "text": text, "buttons": [], "chs": old.get("chs", []),
                                "top": True, "msgs": old.get("msgs", [])})
    await state.clear()
    await studio(u, m.from_user.id)


@r.callback_query(F.data.startswith("st:"))
async def st_cb(c: CallbackQuery, u: dict, state: FSMContext):
    await c.answer()
    act, uid = c.data[3:], c.from_user.id
    if act == "fresh":
        for mid in (await dget(uid) or {}).get("msgs", []):
            await kill(uid, mid)
        await ddel(uid)
        await state.set_state(St.content)
        return await out(c, t(u, "ask_content"), back_kb(u))
    d = await dget(uid)
    if not d:
        return await out(c, t(u, "expired"), main_kb(u))
    if act == "resume":
        return await studio(u, uid)
    if act == "cancel":
        for mid in d.get("msgs", []):
            await kill(uid, mid)
        await ddel(uid)
        await state.clear()
        return await show_menu(c, u)
    if act == "cap":
        await state.set_state(St.caption)
        return await c.message.answer(t(u, "ask_caption"))
    if act == "btn":
        await state.set_state(St.buttons)
        return await c.message.answer(t(u, "ask_buttons"))
    if act == "ch":
        return await chpick(c, u, d)
    if act == "top":
        d["top"] = not d.get("top", True)
        await dset(uid, d)
        return await studio(u, uid)
    if act == "now":
        chs = sel_channels(u, d)
        if not chs:
            return await chpick(c, u, d)
        texts = {ch["id"]: final_text(ch, d) for ch in chs}
        if any(too_long(d["type"], x, u) for x in texts.values()):
            return await c.message.answer(t(u, "too_long", n=4096 if d["type"] == "text" else 1024))
        await out(c, t(u, "sending"))
        ok, bad = await publish(u, d, chs, texts, record=True)
        if ok:
            await uset(u, total=u.get("total", 0) + 1)
            for mid in d.get("msgs", []):
                await kill(uid, mid)
            await ddel(uid)
        why = "\n".join(f"• {esc(ch['title'])}: {esc(e)}" for ch, e in bad[:5])
        return await out(c, t(u, "posted", ok=len(ok), bad=len(bad)) + ("\n" + why if why else ""),
                         kb([(t(u, "b_new"), "np"), (t(u, "b_back"), "menu")]))
    if act == "sch":
        if not sel_channels(u, d):
            return await chpick(c, u, d)
        await state.set_state(St.sched)
        return await c.message.answer(t(u, "ask_time", tz=fmt_tz(u.get("tz", 330))))


async def chpick(c, u, d):
    sel = set(d.get("chs", []))
    rows = [[(("✅ " if ch["id"] in sel else "⬜ ") + ch["title"][:30], f"pk:{ch['id']}")] for ch in u["channels"]]
    rows.append([(t(u, "b_all"), "pk:all"), (t(u, "b_done"), "pk:done")])
    await out(c, t(u, "sel_ch"), kb(*rows))


@r.callback_query(F.data.startswith("pk:"))
async def pk(c: CallbackQuery, u: dict):
    await c.answer()
    uid, a = c.from_user.id, c.data[3:]
    d = await dget(uid)
    if not d:
        return await out(c, t(u, "expired"), main_kb(u))
    if a == "done":
        return await studio(u, uid)
    if a == "all":
        d["chs"] = [ch["id"] for ch in u["channels"]]
    elif re.fullmatch(r"-?\d+", a):
        cid = int(a)
        d["chs"] = [x for x in d.get("chs", []) if x != cid] if cid in d.get("chs", []) else d.get("chs", []) + [cid]
    await dset(uid, d)
    await chpick(c, u, d)


@r.message(St.caption)
async def set_caption(m: Message, u: dict, state: FSMContext):
    d = await dget(m.from_user.id)
    if not d:
        await state.clear()
        return await m.answer(t(u, "expired"))
    text = "" if (m.text or "").strip().lower() == "clear" else (m.html_text if (m.text or m.caption) else "")
    if d["type"] == "text" and not text.strip():
        return await m.answer(t(u, "empty_post"))
    d["text"] = text
    await dset(m.from_user.id, d)
    await state.clear()
    await studio(u, m.from_user.id)


@r.message(St.buttons, F.text)
async def set_buttons(m: Message, u: dict, state: FSMContext):
    d = await dget(m.from_user.id)
    if not d:
        await state.clear()
        return await m.answer(t(u, "expired"))
    try:
        rows = [] if m.text.strip().lower() == "clear" else parse_buttons(m.text)
    except ValueError:
        return await m.answer(t(u, "bad_buttons"))
    d["buttons"] = rows
    await dset(m.from_user.id, d)
    await state.clear()
    await studio(u, m.from_user.id)


# ───────────────────────── SCHEDULE / QUEUE ─────────────────────────
@r.message(St.sched, F.text)
async def sched_time(m: Message, u: dict, state: FSMContext):
    try:
        ts = parse_when(m.text, u.get("tz", 330))
    except ValueError:
        ts = None
    if not ts:
        return await m.answer(t(u, "bad_time"))
    await state.update_data(at=ts)
    await m.answer(t(u, "ask_repeat"), reply_markup=kb([(t(u, "rep_none"), "rp:none"), (t(u, "rep_daily"), "rp:daily"), (t(u, "rep_weekly"), "rp:weekly")]))


@r.callback_query(F.data.startswith("rp:"))
async def rp(c: CallbackQuery, u: dict, state: FSMContext):
    await c.answer()
    at, d = (await state.get_data()).get("at"), await dget(c.from_user.id)
    if not at or not d:
        return await out(c, t(u, "expired"), main_kb(u))
    rep = c.data[3:]
    docs = [{"_id": secrets.token_hex(4), "uid": u["_id"], "chs": [ch], "at": at, "rep": rep, "quiet": False,
             "d": {"type": d["type"], "file": d.get("file"), "text": final_text(ch, d), "buttons": d.get("buttons") or []}}
            for ch in sel_channels(u, d)]
    await db.sched.insert_many(docs)
    for mid in d.get("msgs", []):
        await kill(u["_id"], mid)
    await ddel(u["_id"])
    await state.clear()
    await out(c, t(u, "scheduled", when=fmt_when(at, u.get("tz", 330)), rep=t(u, "rep_" + rep)), kb([(t(u, "b_queue"), "queue")], [(t(u, "b_back"), "menu")]))


async def queue_screen(ev, u):
    items = await db.sched.find({"uid": u["_id"]}).sort("at", 1).to_list(15)
    if not items:
        return await out(ev, t(u, "queue_empty"), back_kb(u))
    lines, rows = [t(u, "queue_title")], []
    for i, s in enumerate(items, 1):
        ch = s["chs"][0]["title"] if s.get("chs") else ""
        lines.append(f"{i}. {fmt_when(s['at'], u.get('tz', 330))} • {t(u, 'rep_' + s['rep'])} • {esc(ch)[:18]} • {esc(snippet(s['d'].get('text', ''), 22))}")
        rows.append([(f"🗑 #{i}", f"qd:{s['_id']}")])
    rows.append([(t(u, "b_back"), "menu")])
    await out(ev, "\n".join(lines), kb(*rows))


@r.callback_query(F.data == "queue")
async def queue_cb(c: CallbackQuery, u: dict, state: FSMContext):
    await c.answer()
    await state.clear()
    await queue_screen(c, u)


@r.callback_query(F.data.startswith("qd:"))
async def qd(c: CallbackQuery, u: dict):
    await db.sched.delete_one({"_id": c.data[3:], "uid": u["_id"]})
    await c.answer(t(u, "deleted"))
    await queue_screen(c, u)


# ───────────────────────── LINK POST ─────────────────────────
URL_RE = re.compile(r"(?:https?://|www\.|(?:t\.me|telegram\.me|telegram\.dog)/)[^\s<>\"']+", re.I)
LP_MAX = 50
DEFAULT_LABEL = "𝗢ᴜʀ'ꜱ"
_SMALL = str.maketrans("abcdefghijklmnopqrstuvwxyz", "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀꜱᴛᴜᴠᴡxʏᴢ")
NUMS = "❶❷❸❹❺❻❼❽❾❿⓫⓬⓭⓮⓯⓰⓱⓲⓳⓴"


def sc(x):
    return (x or "").lower().translate(_SMALL)


def num(i):
    return NUMS[i - 1] if 1 <= i <= 20 else f"{i}."


def _mapch(ch, up, lo):
    if "A" <= ch <= "Z":
        return chr(up + ord(ch) - 65)
    if "a" <= ch <= "z":
        return chr(lo + ord(ch) - 97)
    return ch


def bsans(x):
    return "".join(_mapch(c, 0x1D5D4, 0x1D5EE) for c in x)


def bserif(x):
    return "".join(_mapch(c, 0x1D400, 0x1D41A) for c in x)


LABELS = [DEFAULT_LABEL, sc("our's"), bserif("OUR'S"), bsans("Our Channel"), sc("our channel"),
          sc("join us"), bsans("Join Us"), sc("main channel")]
CONTACT_TXT = "📩 " + sc("cross & link post available • contact admin")


def norm_url(x):
    x = x.rstrip(".,;:!?)]}»'\"")
    if re.match(r"(www\.|t\.me/|telegram\.me/|telegram\.dog/)", x, re.I):
        x = "https://" + x
    return x


def parse_links(m):
    """Returns (items, dupes). Link cleaner: only duplicate links are removed."""
    text = m.text or m.caption or ""
    items, seen, dupes = [], set(), 0

    def add(url, label=None):
        nonlocal dupes
        url = norm_url(url)
        low = url.lower()
        if low in seen:
            dupes += 1
        elif len(items) < LP_MAX:
            seen.add(low)
            items.append({"url": url, "label": label})
    for line in text.splitlines():
        urls = URL_RE.findall(line)
        label = None
        if len(urls) == 1:
            label = URL_RE.sub("", line).strip(" \t:-–—|>•·→➤🔗")[:60] or None
        for x in urls:
            add(x, label)
    for e in (m.entities or m.caption_entities or []):
        if e.type == "text_link" and e.url:
            add(e.url)
    return items, dupes


def lp_text(items, ours, label, contact, top="", n0=1):
    if len(items) == 1:
        it = items[0]
        body = (f"<b>{esc(sc(it['label']))}</b>\n" if it["label"] else "") + esc(it["url"])
    else:
        body = "\n".join((f"{num(i)} <b>{esc(sc(it['label']))}</b>\n    ➜ {esc(it['url'])}" if it["label"]
                          else f"{num(i)} ➜ {esc(it['url'])}") for i, it in enumerate(items, n0))
    parts = [top] if top else []
    parts.append(f"<blockquote>{body}</blockquote>")
    if ours:
        parts.append(f"<b>{esc(label, quote=False)}</b> ➜ {esc(ours)}")
    if contact:
        parts.append(f'<blockquote>{esc(CONTACT_TXT)} ➜ <a href="https://t.me/{contact}">@{contact}</a></blockquote>')
    return "\n\n".join(parts)


def make_posts(items, separate, cfg, top=""):
    ours, label, contact = cfg.get("ours", ""), cfg.get("label") or DEFAULT_LABEL, cfg.get("contact", "")
    if separate:
        groups = [[it] for it in items]
    else:
        groups, cur = [], []
        for it in items:
            if cur and len(lp_text(cur + [it], ours, label, contact, top)) > 3300:
                groups.append(cur)
                cur = []
            cur.append(it)
        if cur:
            groups.append(cur)
    posts, n = [], 1
    for g in groups:
        posts.append(lp_text(g, ours, label, contact, top, n))
        n += len(g)
    return posts


def top_for(ch, data):
    mode = data.get("top_mode", "auto")
    if mode == "none":
        return ""
    if mode == "once":
        return data.get("top_once", "")
    return active_top(ch)


async def fetch_title(session, url):
    if not re.match(r"https?://(t|telegram)\.me/", url, re.I):
        return None
    try:
        async with session.get(url, timeout=aiohttp.ClientTimeout(total=6), headers={"User-Agent": "Mozilla/5.0"}) as resp:
            if resp.status != 200:
                return None
            page = await resp.text(errors="ignore")
        mt = re.search(r'<meta property="og:title" content="([^"]+)"', page)
        title = html.unescape(mt.group(1)).strip() if mt else ""
        if not title or title.lower() == "telegram" or title.lower().startswith("telegram:"):
            return None
        return title[:40]
    except Exception:
        return None


async def auto_titles(items):
    todo = [it for it in items if not it["label"]]
    if not todo:
        return
    sem = asyncio.Semaphore(8)
    async with aiohttp.ClientSession() as session:
        async def one(it):
            async with sem:
                it["label"] = await fetch_title(session, it["url"])
        await asyncio.gather(*[one(it) for it in todo])


async def lp_open(ev, u, state):
    await state.clear()
    if not u["channels"]:
        return await out(ev, t(u, "no_channel"), kb([(t(u, "b_channels"), "chs")], [(t(u, "b_back"), "menu")]))
    await state.set_state(St.lp_links)
    await out(ev, t(u, "lp_ask_links", max=LP_MAX), back_kb(u))


async def lp_pick(ev, u, state):
    if len(u["channels"]) == 1:
        return await lp_select(ev, u, state, [u["channels"][0]["id"]])
    rows = [[(f"📢 {ch['title'][:30]}", f"lp:go:{ch['id']}")] for ch in u["channels"]]
    rows += [[(t(u, "b_all"), "lp:go:all")], [(t(u, "b_back"), "menu")]]
    await out(ev, t(u, "lp_pick_ch"), kb(*rows))


async def lp_select(ev, u, state, cids):
    await state.update_data(targets=cids, top_mode="auto", top_once="")
    await lp_continue(ev, u, state)


async def lp_continue(ev, u, state):
    """Make sure every target channel has its saved details, then show the preview."""
    data = await state.get_data()
    for cid in data.get("targets", []):
        ch = get_ch(u, cid)
        if ch and not (ch.get("lp") or {}).get("done"):
            await state.update_data(wiz=True)
            return await ask_ours(ev, u, state, cid, True, t(u, "lp_setup", title=esc(ch["title"])))
    await lp_preview(ev, u, state, u["_id"])


async def lp_controls(ev, u, state, new=False):
    d = await state.get_data()
    txt = t(u, "lp_ready2", n=d.get("pv_n", 0), ch=d.get("pv_names", "")) + "\n" + t(u, "lp_topline", m=t(u, "tm_" + d.get("top_mode", "auto")))
    rows = [[(t(u, "b_send"), "lp:t:0")],
            [(t(u, "b_min"), "lp:u:m"), (t(u, "b_hour"), "lp:u:h"), (t(u, "b_day"), "lp:u:d")],
            [(t(u, "b_edit"), "lp:ed"), (t(u, "b_top"), "lp:tm")], [(t(u, "b_back"), "menu")]]
    if new:
        await bot.send_message(u["_id"], txt, reply_markup=kb(*rows))
    else:
        await out(ev, txt, kb(*rows))


async def lp_preview(ev, u, state, uid):
    data = await state.get_data()
    items = data.get("links")
    chs = [get_ch(u, c) for c in data.get("targets", []) if get_ch(u, c)]
    if not items or not chs:
        await state.clear()
        return await out(ev, t(u, "expired"), main_kb(u))
    posts = make_posts(items, data.get("sep", False), chs[0].get("lp") or {}, top_for(chs[0], data))
    await state.set_state(None)
    await state.update_data(pv_n=len(posts), pv_names=", ".join(esc(c["title"]) for c in chs))
    try:
        await send_post(uid, {"type": "text", "text": posts[0], "buttons": []}, with_footer(u))
    except TelegramAPIError as e:
        await bot.send_message(uid, "⚠️ " + esc(str(e))[:150])
    await lp_controls(ev, u, state, new=True)


async def lp_send(c, u, state, uid, interval):
    data = await state.get_data()
    items, sep = data.get("links"), data.get("sep", False)
    chs = [get_ch(u, x) for x in data.get("targets", []) if get_ch(u, x)]
    if not items or not chs:
        return await out(c, t(u, "expired"), main_kb(u))
    await out(c, t(u, "sending"))
    batch = {"_id": secrets.token_hex(4), "uid": uid, "ts": time.time(), "n": len(items), "k": 0, "msgs": [],
             "src": {"links": items, "sep": sep}}
    mk = lambda p: {"type": "text", "file": None, "text": p, "buttons": []}
    okc, docs, now = 0, [], time.time()
    for ch in chs:
        posts = make_posts(items, sep, ch.get("lp") or {}, top_for(ch, data))
        batch["k"] += len(posts)
        for i, p in enumerate(posts):
            if interval == 0:
                ok, _ = await publish(u, mk(p), [ch])
                okc += bool(ok)
                batch["msgs"] += [{"id": x["id"], "mid": mid} for x, mid in ok]
                await asyncio.sleep(0.5)
            else:
                docs.append({"_id": secrets.token_hex(4), "uid": uid, "d": mk(p), "chs": [ch], "at": now + i * interval * 60,
                             "rep": "none", "quiet": True})
    if interval == 0:
        res = t(u, "lp_done", ok=okc, n=batch["k"])
        await uset(u, total=u.get("total", 0) + okc)
    else:
        docs[-1]["quiet"] = False
        await db.sched.insert_many(docs)
        batch["drip"] = True
        res = t(u, "lp_drip_ok", n=batch["k"], m=fmt_every(u, interval))
    await db.lpbatches.insert_one(batch)
    await state.clear()
    await c.message.answer(res, reply_markup=kb([(t(u, "b_linkpost"), "lp")], [(t(u, "b_back"), "menu")]))
    bg(log(f"🔗 Link posts: {batch['k']} post(s), interval {interval}m"))


async def lp_edit_list(ev, u, state):
    items = (await state.get_data()).get("links", [])
    rows = [[(f"{num(i)} {(it['label'] or short(it['url']))[:30]}", f"lp:e:{i - 1}")] for i, it in enumerate(items, 1)]
    rows.append([(t(u, "b_done"), "lp:pv")])
    await out(ev, t(u, "lp_edit_title"), kb(*rows))


UNITS = {"m": (1, (5, 10, 15, 20, 30, 45), "w_min"), "h": (60, (1, 2, 3, 4, 6, 12), "w_hour"), "d": (1440, (1, 2, 3, 5, 7, 14), "w_day")}


@r.callback_query(F.data == "lp")
async def lp_cb_open(c: CallbackQuery, u: dict, state: FSMContext):
    await c.answer()
    await lp_open(c, u, state)


@r.callback_query(F.data.startswith("lp:"))
async def lp_cb(c: CallbackQuery, u: dict, state: FSMContext):
    await c.answer()
    a, uid = c.data[3:], c.from_user.id
    p = a.split(":")
    if p[0] == "sep":
        await state.update_data(sep=p[1] == "1")
        return await lp_pick(c, u, state)
    if p[0] == "go" and len(p) == 2:
        if p[1] == "all":
            cids = [x["id"] for x in u["channels"]]
        else:
            cids = [int(p[1])] if re.fullmatch(r"-?\d+", p[1]) else []
        return await lp_select(c, u, state, cids)
    if a == "pv":
        return await lp_preview(c, u, state, uid)
    if a == "ctl":
        await state.set_state(None)
        return await lp_controls(c, u, state)
    if p[0] == "t" and len(p) == 2 and p[1].isdigit():
        return await lp_send(c, u, state, uid, int(p[1]))
    if p[0] == "u" and len(p) == 2 and p[1] in UNITS:
        mult, nums, wkey = UNITS[p[1]]
        items = [(str(n), f"lp:t:{n * mult}") for n in nums]
        return await out(c, t(u, "lp_num", unit=t(u, wkey)),
                         kb(items[:3], items[3:], [(t(u, "tz_other"), f"lp:uc:{p[1]}")], [(t(u, "b_back"), "lp:ctl")]))
    if p[0] == "uc" and len(p) == 2 and p[1] in UNITS:
        await state.set_state(St.lp_every)
        await state.update_data(unit=p[1])
        return await out(c, t(u, "lp_num", unit=t(u, UNITS[p[1]][2])), back_kb(u, f"lp:u:{p[1]}"))
    # ---- top message for this batch ----
    if a == "tm":
        return await out(c, t(u, "lp_tm_title"), kb([(t(u, "tm_a_btn"), "lp:tm:a")], [(t(u, "tm_n_btn"), "lp:tm:n")],
                                                    [(t(u, "tm_o_btn"), "lp:tm:o")], [(t(u, "b_back"), "lp:ctl")]))
    if p[0] == "tm" and len(p) == 2:
        if p[1] == "o":
            await state.set_state(St.lp_once)
            return await out(c, t(u, "tp_ask"), back_kb(u, "lp:tm"))
        await state.update_data(top_mode="auto" if p[1] == "a" else "none")
        return await lp_preview(c, u, state, uid)
    # ---- edit links ----
    if a == "ed":
        return await lp_edit_list(c, u, state)
    if p[0] in ("e", "er", "ex") and len(p) == 2 and p[1].isdigit():
        items, i = (await state.get_data()).get("links", []), int(p[1])
        if i >= len(items):
            return await lp_edit_list(c, u, state)
        if p[0] == "e":
            it = items[i]
            return await out(c, f"{num(i + 1)} <b>{esc(it['label'] or '—')}</b>\n{esc(it['url'])}",
                             kb([(t(u, "b_rename"), f"lp:er:{i}"), (t(u, "b_delete"), f"lp:ex:{i}")], [(t(u, "b_back"), "lp:ed")]))
        if p[0] == "er":
            await state.set_state(St.lp_rename)
            await state.update_data(idx=i)
            return await out(c, t(u, "lp_rename_ask"), back_kb(u, "lp:ed"))
        items.pop(i)
        await state.update_data(links=items)
        if not items:
            return await lp_open(c, u, state)
        return await lp_edit_list(c, u, state)


@r.message(St.lp_links)
async def lp_links(m: Message, u: dict, state: FSMContext):
    items, dupes = parse_links(m)
    if not items:
        return await m.answer(t(u, "lp_none"))
    if u.get("autotitle"):
        note = await m.answer(t(u, "lp_titles"))
        await auto_titles(items)
        await kill(m.chat.id, note.message_id)
    await state.update_data(links=items, sep=False, targets=[], top_mode="auto", top_once="")
    if dupes:
        await m.answer(t(u, "lp_dupes", d=dupes))
    if len(items) == 1:
        return await lp_pick(m, u, state)
    await m.answer(t(u, "lp_found", n=len(items)),
                   reply_markup=kb([(t(u, "b_sep", n=len(items)), "lp:sep:1")], [(t(u, "b_one"), "lp:sep:0")]))


@r.message(St.lp_every, F.text)
async def lp_every(m: Message, u: dict, state: FSMContext):
    mult = {"m": 1, "h": 60, "d": 1440}.get((await state.get_data()).get("unit"), 1)
    txt = m.text.strip()
    if not txt.isdigit() or not 1 <= int(txt) <= 999 or int(txt) * mult > 43200:
        return await m.answer(t(u, "lp_every_bad"))
    await state.set_state(None)
    await lp_send(Fake(m), u, state, m.from_user.id, int(txt) * mult)


@r.message(St.lp_rename, F.text)
async def lp_rename(m: Message, u: dict, state: FSMContext):
    data = await state.get_data()
    items, i = data.get("links", []), data.get("idx", -1)
    if 0 <= i < len(items):
        lab = m.text.strip()[:60]
        items[i]["label"] = None if lab.lower() == "clear" else lab
        await state.update_data(links=items)
    await state.set_state(None)
    await lp_edit_list(m, u, state)


@r.message(St.lp_once)
async def lp_once(m: Message, u: dict, state: FSMContext):
    html_ = m.html_text if (m.text or m.caption) else ""
    if not html_.strip():
        return await m.answer(t(u, "tp_ask"))
    if len(html_) > 1000:
        return await m.answer(t(u, "too_long", n=1000))
    await state.update_data(top_mode="once", top_once=html_)
    await state.set_state(None)
    await lp_preview(m, u, state, m.from_user.id)


# ───────────────────────── HISTORY (new posts + link batches) ─────────────────────────
async def hist_screen(ev, u):
    uid = u["_id"]
    ps = await db.posts.find({"uid": uid}).sort("ts", -1).to_list(8)
    ls = await db.lpbatches.find({"uid": uid}).sort("ts", -1).to_list(8)
    items = sorted([("p", x) for x in ps] + [("l", x) for x in ls], key=lambda z: z[1]["ts"], reverse=True)[:8]
    if not items:
        return await out(ev, t(u, "hist_empty"), back_kb(u))
    lines, rows = [t(u, "hist_title")], []
    for i, (kind, x) in enumerate(items, 1):
        if kind == "p":
            lines.append(f"{i}. 📝 {fmt_when(x['ts'], u.get('tz', 330))} • {esc(snippet(x['d'].get('text', ''), 26))}")
        else:
            lines.append(f"{i}. 🔗 {fmt_when(x['ts'], u.get('tz', 330))} • {x['n']} 🔗 • {x['k']} post(s)" + (" ⏱" if x.get("drip") else ""))
        has_msgs = bool(x.get("res") if kind == "p" else x.get("msgs"))
        rows.append([(f"↩️ #{i}", f"hr:{kind}:{x['_id']}")] + ([(f"🗑 #{i}", f"hd:{kind}:{x['_id']}")] if has_msgs else []))
    rows.append([(t(u, "b_back"), "menu")])
    await out(ev, "\n".join(lines), kb(*rows))


@r.callback_query(F.data == "hist")
async def hist_cb(c: CallbackQuery, u: dict, state: FSMContext):
    await c.answer()
    await state.clear()
    await hist_screen(c, u)


@r.callback_query(F.data.startswith("hr:"))
async def hist_repost(c: CallbackQuery, u: dict, state: FSMContext):
    await c.answer()
    _, kind, hid = c.data.split(":")
    uid = c.from_user.id
    if kind == "p":
        x = await db.posts.find_one({"_id": hid, "uid": uid})
        if not x:
            return
        old = await dget(uid) or {}
        await dset(uid, {**x["d"], "buttons": x["d"].get("buttons") or [], "chs": [], "top": True, "msgs": old.get("msgs", [])})
        return await studio(u, uid)
    x = await db.lpbatches.find_one({"_id": hid, "uid": uid})
    if not x:
        return
    await state.update_data(links=x["src"]["links"], sep=x["src"]["sep"], targets=[], top_mode="auto", top_once="")
    await lp_pick(c, u, state)


@r.callback_query(F.data.startswith("hd:"))
async def hist_delete(c: CallbackQuery, u: dict):
    _, kind, hid = c.data.split(":")
    if kind == "p":
        x = await db.posts.find_one({"_id": hid, "uid": u["_id"]})
        if x:
            await asyncio.gather(*[kill(y["id"], y["mid"]) for y in x["res"]])
            await db.posts.delete_one({"_id": hid})
    else:
        x = await db.lpbatches.find_one({"_id": hid, "uid": u["_id"]})
        if x:
            await asyncio.gather(*[kill(y["id"], y["mid"]) for y in x.get("msgs", [])])
            await db.lpbatches.delete_one({"_id": hid})
    await c.answer(t(u, "deleted"))
    await hist_screen(c, u)


# ───────────────────────── BACKGROUND LOOPS ─────────────────────────
async def run_sched(s):
    u = await db.users.find_one({"_id": s["uid"]})
    if not u:
        return
    if s["rep"] != "none":
        step = 86400 if s["rep"] == "daily" else 604800
        nxt = s["at"]
        while nxt <= time.time():
            nxt += step
        await db.sched.insert_one({**s, "at": nxt})
    ok, bad = await publish(u, s["d"], s["chs"])
    if s.get("quiet"):
        return
    try:
        await bot.send_message(u["_id"], t(u, "sched_done", ok=len(ok), bad=len(bad)))
    except TelegramAPIError:
        pass


async def sched_loop():
    while True:
        try:
            while True:
                s = await db.sched.find_one_and_delete({"at": {"$lte": time.time()}})
                if not s:
                    break
                bg(run_sched(s))
        except Exception:
            log_.exception("sched_loop")
        await asyncio.sleep(10)


COLL = ["users", "settings", "sched", "posts", "lpbatches"]


async def make_backup():
    data = {}
    for c in COLL:
        data[c] = [d async for d in db[c].find({})]
    return json.dumps(data, default=str, ensure_ascii=False).encode()


async def do_backup(to=None):
    raw = await make_backup()
    f = BufferedInputFile(raw, filename=f"backup_{utcnow().strftime('%Y%m%d_%H%M')}.json")
    await bot.send_document(to or STORAGE or OWNER, f, caption="💾 DB backup")
    CFG["last_backup"] = time.time()
    await save_cfg()


async def backup_loop():
    await asyncio.sleep(90)
    while True:
        try:
            if time.time() - CFG.get("last_backup", 0) >= 86400:
                await do_backup()
        except Exception:
            log_.exception("backup_loop")
        await asyncio.sleep(3600)


async def keepalive():
    url = os.getenv("RENDER_EXTERNAL_URL")
    if not url:
        return
    async with aiohttp.ClientSession() as s:
        while True:
            await asyncio.sleep(600)
            try:
                await s.get(url)
            except Exception:
                pass


async def web_start():
    app = web.Application()
    app.router.add_get("/", lambda _: web.Response(text="ok"))
    run = web.AppRunner(app)
    await run.setup()
    await web.TCPSite(run, "0.0.0.0", PORT).start()


# ───────────────────────── ADMIN (owner only) ─────────────────────────
BACK = [("⬅️ Panel", "ad:home")]


def admin_kb():
    return kb([("📊 Stats", "ad:stats"), ("🔑 Access", "ad:ac")],
              [("🖼 Banner & intro", "ad:bn"), ("🛠 Maintenance", "ad:mt")],
              [("💾 Backup / Restore", "ad:bk")], [("⬅️ Back", "menu")])


async def ask(ev, state, act, prompt, back="ad:home", **ctx):
    await state.set_state(AS.input)
    await state.update_data(act=act, **ctx)
    await out(ev, prompt, kb([("❌ Cancel", back)]))


async def stats_text():
    now = time.time()
    agg = await db.users.aggregate([{"$group": {"_id": None, "p": {"$sum": "$total"},
                                                "c": {"$sum": {"$size": {"$ifNull": ["$channels", []]}}}}}]).to_list(1)
    posts, chans = (agg[0]["p"], agg[0]["c"]) if agg else (0, 0)
    week = await db.posts.count_documents({"ts": {"$gt": now - 7 * 86400}})
    lw = await db.lpbatches.aggregate([{"$match": {"ts": {"$gt": now - 7 * 86400}}}, {"$group": {"_id": None, "k": {"$sum": "$k"}}}]).to_list(1)
    sch = await db.sched.count_documents({})
    top = await db.users.find({}).sort("total", -1).limit(8).to_list(8)
    lines = "\n".join(f"{i}. {esc(x.get('name', '?'))[:20]} — {x.get('total', 0)} posts • {len(x.get('channels', []))} channels" for i, x in enumerate(top, 1))
    return (f"📊 <b>Stats</b>\n👥 People: {await db.users.count_documents({})} (allowed {len(CFG['allowed'])})\n📢 Channels: {chans}\n"
            f"📝 Posts: {posts} • last 7 days: {week + (lw[0]['k'] if lw else 0)}\n⏰ Scheduled: {sch}\n\n🏆 <b>Most active</b>\n{lines}")


async def access_screen(c):
    ids = CFG.get("allowed", [])
    names = {x["_id"]: x.get("name", "?") async for x in db.users.find({"_id": {"$in": ids}})}
    rows = [[(f"👤 {names.get(i, '?')[:20]} • {i}", f"ad:acv:{i}")] for i in ids] + [[("➕ Add person", "ad:aca")], BACK]
    await out(c, f"🔑 <b>Access</b> — private bot\nAllowed people: <b>{len(ids)}</b>\nNew people can tap “Request access” and you get Allow / Deny.", kb(*rows))


async def access_card(c, x):
    ud = await db.users.find_one({"_id": x}) or {}
    chs = "\n".join(f"• {esc(ch['title'])} <code>{ch['id']}</code>" for ch in ud.get("channels", [])) or "—"
    await out(c, f"👤 <b>{esc(ud.get('name', '?'))}</b> @{esc(ud.get('un') or '-')}\n🆔 <code>{x}</code>\n📝 Posts: {ud.get('total', 0)}\n\n📢 <b>Channels</b>\n{chs}",
              kb([("🚫 Revoke access", f"ad:acr:{x}")], [("⬅️ Access", "ad:ac")]))


async def restore_from(doc):
    data = json.loads((await bot.download(doc)).read().decode())
    for c in COLL:
        if c in data:
            await db[c].delete_many({})
            if data[c]:
                await db[c].insert_many(data[c])
    await load_cfg()
    UC.clear()


@admin_r.callback_query(F.data.startswith("ad:"))
async def ad_cb(c: CallbackQuery, u: dict, state: FSMContext):
    await c.answer()
    await state.clear()
    p = c.data.split(":")
    a, uid = p[1], c.from_user.id
    if a == "home":
        return await out(c, "🛠 <b>Admin</b>", admin_kb())
    if a == "bskip":
        CFG["banner_skip"] = True
        await save_cfg()
        return await send_intro(uid, u)
    if a == "stats":
        return await out(c, await stats_text(), kb([("🔄 Refresh", "ad:stats")], BACK))
    # ── access ──
    if a == "ac":
        return await access_screen(c)
    if a == "acv":
        return await access_card(c, int(p[2]))
    if a == "aca":
        return await ask(c, state, "acc_add", "➕ Send the person's <b>Telegram ID</b>, or forward one of their messages.", "ad:ac")
    if a == "acr":
        x = int(p[2])
        if x in CFG["allowed"]:
            CFG["allowed"].remove(x)
            await save_cfg()
        return await access_screen(c)
    if a in ("acok", "acno"):
        x = int(p[2])
        if a == "acno":
            return await out(c, f"❌ Denied <code>{x}</code>", kb(BACK))
        if x not in CFG["allowed"]:
            CFG["allowed"].append(x)
            await save_cfg()
        try:
            await bot.send_message(x, "✅ <b>Access granted!</b> Send /start to begin.")
        except TelegramAPIError:
            pass
        return await out(c, f"✅ Allowed <code>{x}</code>", kb(BACK))
    # ── banner & intro ──
    if a == "bn":
        return await out(c, f"🖼 <b>Banner &amp; intro</b>\nBanner: {'✅ set' if CFG.get('banner') else '❌ none'}\nIntro text: {'✅ custom' if CFG.get('intro') else 'default (per language)'}",
                         kb([("🖼 Set banner", "ad:bns"), ("📝 Set intro text", "ad:bni")], [("👁 Preview", "ad:bnp"), ("♻️ Reset intro", "ad:bnr")],
                            [("🗑 Remove banner", "ad:bnx")], BACK))
    if a == "bns":
        return await ask(c, state, "banner", "🖼 Send the banner <b>photo</b>.", "ad:bn")
    if a == "bni":
        return await ask(c, state, "intro", "📝 Send the new intro text (formatting works, max ~1000 characters).", "ad:bn")
    if a in ("bnr", "bnx"):
        if a == "bnr":
            CFG["intro"] = ""
        else:
            CFG["banner"], CFG["banner_skip"] = "", True
        await save_cfg()
        return await ad_cb_show_bn(c)
    if a == "bnp":
        return await send_intro(uid, u, False)
    # ── maintenance ──
    if a in ("mt", "mtt"):
        if a == "mtt":
            CFG["maintenance"] = not CFG["maintenance"]
            await save_cfg()
        return await out(c, f"🛠 <b>Maintenance</b>: {'ON' if CFG['maintenance'] else 'OFF'}\nMessage: {esc(CFG.get('maint_msg') or 'default')}\n\nWhile ON, only you can use the bot.",
                         kb([("🔁 Toggle", "ad:mtt"), ("✏️ Set message", "ad:mtm")], BACK))
    if a == "mtm":
        return await ask(c, state, "mtm", "✏️ Send the maintenance message (or <code>clear</code> for the default).", "ad:mt")
    # ── backup ──
    if a == "bk":
        last = fmt_when(CFG["last_backup"]) + " UTC" if CFG.get("last_backup") else "never"
        return await out(c, f"💾 <b>Backup</b>\nLast backup: {last}\nAn automatic backup is sent every 24 hours.",
                         kb([("💾 Backup now", "ad:bkn")], [("♻️ Restore from file", "ad:bkr")], BACK))
    if a == "bkn":
        return await do_backup(uid)
    if a == "bkr":
        return await ask(c, state, "restore", "♻️ Send the backup <b>.json file</b>. ⚠️ This replaces the current data.", "ad:bk")


async def ad_cb_show_bn(c):
    await out(c, f"🖼 <b>Banner &amp; intro</b>\nBanner: {'✅ set' if CFG.get('banner') else '❌ none'}\nIntro text: {'✅ custom' if CFG.get('intro') else 'default (per language)'}",
              kb([("🖼 Set banner", "ad:bns"), ("📝 Set intro text", "ad:bni")], [("👁 Preview", "ad:bnp"), ("♻️ Reset intro", "ad:bnr")],
                 [("🗑 Remove banner", "ad:bnx")], BACK))


@admin_r.message(AS.input)
async def admin_input(m: Message, u: dict, state: FSMContext):
    txt = (m.text or "").strip()
    if txt.startswith("/"):
        await state.clear()
        return await start(m, u, state)
    if txt in rk_map():
        await state.clear()
        return await rk_handler(m, u, state, rk_map()[txt])
    data = await state.get_data()
    act, uid = data.get("act"), m.from_user.id
    done = lambda cb="ad:home", label="⬅️ Back": kb([(label, cb)])
    if act in ("banner", "banner_first"):
        if not m.photo:
            return await m.answer("❌ Please send a photo.")
        CFG["banner"] = m.photo[-1].file_id
        await save_cfg()
        if STORAGE:
            bg(backup_msg(m.chat.id, m.message_id))
        await state.clear()
        await m.answer("✅ Banner saved. This is how the intro looks:")
        return await send_intro(uid, u)
    if act == "intro":
        if not m.text or len(m.html_text) > 1000:
            return await m.answer("❌ Send text up to ~1000 characters.")
        CFG["intro"] = m.html_text
        await save_cfg()
        await state.clear()
        await m.answer("✅ Intro text saved.", reply_markup=done("ad:bn"))
        return await send_intro(uid, u, False)
    if act == "acc_add":
        fo, who = m.forward_origin, None
        if fo is not None and getattr(fo, "sender_user", None):
            who = fo.sender_user.id
        elif txt.isdigit():
            who = int(txt)
        if not who:
            return await m.answer("❌ Send a numeric Telegram ID, or forward a message from them (if their privacy hides it, ask them for their ID).")
        if who not in CFG["allowed"]:
            CFG["allowed"].append(who)
            await save_cfg()
        await state.clear()
        try:
            await bot.send_message(who, "✅ <b>Access granted!</b> Send /start to begin.")
        except TelegramAPIError:
            pass
        return await m.answer(f"✅ Access granted to <code>{who}</code>.", reply_markup=done("ad:ac", "⬅️ Access"))
    if act == "mtm":
        CFG["maint_msg"] = "" if txt.lower() == "clear" else m.html_text
        await save_cfg()
        await state.clear()
        return await m.answer("✅ Saved.", reply_markup=done("ad:mt"))
    if act == "restore":
        if not m.document:
            return await m.answer("❌ Send the backup .json file.")
        try:
            await restore_from(m.document)
        except Exception as e:
            return await m.answer("❌ " + esc(str(e))[:200])
        await state.clear()
        return await m.answer("✅ Restored.", reply_markup=done())


# ───────────────────────── MAIN ─────────────────────────
async def main():
    global bot, BOT_ID
    bot = Bot(TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    BOT_ID = (await bot.get_me()).id
    await load_cfg()
    await asyncio.gather(db.sched.create_index("at"), db.sched.create_index("uid"),
                         db.posts.create_index([("uid", 1), ("ts", -1)]), db.lpbatches.create_index([("uid", 1), ("ts", -1)]))
    dp = Dispatcher(storage=MemoryStorage())
    guard = Guard()
    dp.message.outer_middleware(guard)
    dp.callback_query.outer_middleware(guard)
    dp.include_router(admin_r)
    dp.include_router(r)
    await web_start()
    for fn in (sched_loop, backup_loop, keepalive):
        bg(fn())
    await bot.delete_webhook(drop_pending_updates=True)
    await log("✅ Bot started")
    await dp.start_polling(bot, allowed_updates=["message", "callback_query"])


if __name__ == "__main__":
    asyncio.run(main())
