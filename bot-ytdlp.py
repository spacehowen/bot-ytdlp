#!/usr/bin/env python3
import os
import logging
import signal
import sys
import re
import requests
import tempfile
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes, CallbackQueryHandler
import yt_dlp
from colorama import init, Fore, Style

# Inicializar colorama
init()

# Configuración del logging
logging.basicConfig(
    format='%(message)s',
    level=logging.WARNING
)

# Desactivar logs específicos
logging.getLogger('httpx').setLevel(logging.WARNING)
logging.getLogger('telegram').setLevel(logging.WARNING)
logging.getLogger('yt_dlp').setLevel(logging.WARNING)

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

def validate_token(token):
    """Valida el formato del token de Telegram."""
    # El formato típico es "123456789:ABCdefGHIjklMNOpqrsTUVwxyz"
    pattern = r'^\d+:[A-Za-z0-9_-]+$'
    return bool(re.match(pattern, token))

def validate_token_with_api(token):
    """Valida el token haciendo una solicitud a la API de Telegram."""
    try:
        response = requests.get(
            f'https://api.telegram.org/bot{token}/getMe',
            timeout=10  # Timeout de 10 segundos
        )
        if response.status_code == 200:
            data = response.json()
            if data.get('ok'):
                bot_info = data['result']
                return True, bot_info
        return False, None
    except requests.RequestException as e:
        return False, str(e)

def get_token():
    """Solicita el token del bot al usuario."""
    print(f"\n{Fore.CYAN}🤖 Configuración del Bot de YouTube{Style.RESET_ALL}")
    print(f"{Fore.CYAN}{'='*40}{Style.RESET_ALL}")
    
    while True:
        token = input(f"\n{Fore.YELLOW}Por favor, ingresa el token de tu bot de Telegram: {Style.RESET_ALL}").strip()
        
        if not token:
            print(f"{Fore.RED}❌ Error: El token no puede estar vacío.{Style.RESET_ALL}")
            continue
            
        if not validate_token(token):
            print(f"{Fore.RED}❌ Error: El formato del token no es válido.{Style.RESET_ALL}")
            print(f"{Fore.YELLOW}ℹ️  El token debe tener el formato: XXXXXXXXX:YYYYYYYYYYYYYYYYYYYYYYYYYYY{Style.RESET_ALL}")
            continue
            
        # Validar el token con la API de Telegram
        is_valid, result = validate_token_with_api(token)
        
        if isinstance(result, str):
            print(f"{Fore.RED}❌ Error de conexión: {result}{Style.RESET_ALL}")
            continue
            
        if is_valid:
            print(f"\n{Fore.GREEN}✅ Token válido!{Style.RESET_ALL}")
            print(f"{Fore.CYAN}ℹ️  Bot encontrado: {result['first_name']}")
            if result.get('username'):
                print(f"📝 Username: @{result['username']}")
            if result.get('can_join_groups'):
                print(f"👥 Puede ser añadido a grupos: Sí")
            if result.get('can_read_all_group_messages'):
                print(f"📨 Puede leer mensajes de grupo: Sí")
            return token
        else:
            print(f"{Fore.RED}❌ Error: Token inválido o bot no encontrado.{Style.RESET_ALL}")
            continue

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Maneja el comando /start."""
    await update.message.reply_text(
        '¡Hola! 👋\nPor favor, envíame un enlace de YouTube para comenzar.'
    )

async def download_and_send_file(update: Update, context: ContextTypes.DEFAULT_TYPE, is_audio: bool, is_callback: bool = False):
    """Descarga y envía el archivo al usuario."""
    chat_id = update.effective_chat.id
    
    # Verifica si hay un enlace en el contexto del usuario
    if 'last_url' not in context.user_data:
        message = update.callback_query.message if is_callback else update.message
        await message.reply_text('Primero envía un enlace de YouTube.')
        return

    url = context.user_data['last_url']
    message = update.callback_query.message if is_callback else update.message
    await message.reply_text('⏳ Procesando tu solicitud...')

    try:
        # Configura las opciones de descarga
        ydl_opts = {
            'outtmpl': os.path.join(DOWNLOAD_PATH, '%(title)s.%(ext)s'),
            'quiet': True,
            'no_warnings': True,
            'progress_hooks': [],
        }

        if is_audio:
            ydl_opts.update({
                'format': 'bestaudio/best',
                'postprocessors': [{
                    'key': 'FFmpegExtractAudio',
                    'preferredcodec': 'mp3',
                    'preferredquality': '192',
                }],
            })
        else:
            ydl_opts.update({
                'format': 'best',
                'postprocessors': [{
                    'key': 'FFmpegVideoConvertor',
                    'preferedformat': 'mp4',
                }],
            })

        # Descarga el archivo
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            filename = ydl.prepare_filename(info)
            
            # Ajusta la extensión del archivo para audio
            if is_audio:
                filename = os.path.splitext(filename)[0] + '.mp3'
            else:
                filename = os.path.splitext(filename)[0] + '.mp4'

        # Envía el archivo
        with open(filename, 'rb') as file:
            if is_audio:
                await context.bot.send_audio(
                    chat_id=chat_id,
                    audio=file,
                    caption='🎵 Audio descargado'
                )
            else:
                await context.bot.send_video(
                    chat_id=chat_id,
                    video=file,
                    caption='🎥 Video descargado'
                )

        # Limpia el archivo descargado
        os.remove(filename)

    except Exception as e:
        error_message = update.callback_query.message if is_callback else update.message
        await error_message.reply_text(f'❌ Error: {str(e)}')

async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Maneja las respuestas de los botones."""
    query = update.callback_query
    await query.answer()
    
    if 'last_url' not in context.user_data:
        await query.message.reply_text('Primero envía un enlace de YouTube.')
        return
        
    if query.data == 'audio':
        await download_and_send_file(update, context, is_audio=True, is_callback=True)
    elif query.data == 'video':
        await download_and_send_file(update, context, is_audio=False, is_callback=True)

async def handle_url(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Maneja los enlaces recibidos."""
    url = update.message.text
    
    if 'youtube.com' in url or 'youtu.be' in url:
        context.user_data['last_url'] = url
        
        # Crear botones después de recibir el enlace
        keyboard = [
            [
                InlineKeyboardButton("🎵 Descargar como Audio", callback_data='audio'),
                InlineKeyboardButton("🎥 Descargar como Video", callback_data='video')
            ]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await update.message.reply_text(
            '✅ Link recibido. Selecciona el formato de descarga:',
            reply_markup=reply_markup
        )
    else:
        await update.message.reply_text('❌ Por favor, envía un enlace válido de YouTube.')

# Token del bot se solicitará al inicio
TOKEN = None

# Ruta de descarga en el directorio temporal del sistema
DOWNLOAD_PATH = os.path.join(tempfile.gettempdir(), 'bot-ytdlp')

# Asegúrate de que exista el directorio de descargas
os.makedirs(DOWNLOAD_PATH, exist_ok=True)

def main():
    """Función principal del bot."""
    global TOKEN
    
    # Solicitar el token si no está configurado
    if TOKEN is None:
        TOKEN = get_token()
        if not TOKEN:
            logger.error(f"{Fore.RED}❌ No se proporcionó un token. El bot no puede iniciarse.{Style.RESET_ALL}")
            sys.exit(1)

    # Manejo de señales para cerrar gracefully
    def signal_handler(sig, frame):
        print(f"\n{Fore.YELLOW}👋 Cerrando el bot...{Style.RESET_ALL}")
        sys.exit(0)

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    try:
        # Crea la aplicación
        application = Application.builder().token(TOKEN).build()

        # Agrega los manejadores
        application.add_handler(CommandHandler("start", start))
        application.add_handler(CallbackQueryHandler(button_callback))
        application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_url))

        # Inicia el bot
        print(f"\n{Fore.GREEN}✅ Bot iniciado exitosamente!{Style.RESET_ALL}")
        print(f"{Fore.YELLOW}ℹ️  Presiona Ctrl+C para detener.{Style.RESET_ALL}")
        application.run_polling(allowed_updates=Update.ALL_TYPES)

    except Exception as e:
        print(f"\n{Fore.RED}❌ Error al iniciar el bot: {e}{Style.RESET_ALL}")
        sys.exit(1)


if __name__ == '__main__':
    main()