# web_gen/db_queries.py
import os
from datetime import datetime
import math
from database import get_file_size_by_path
from utils import human_readable_size
from web_gen.text_formatter import TelegramToHTMLConverter
from web_gen.text_filters import load_rules, clean_text

html_converter = TelegramToHTMLConverter()

def get_db_stats(conn):
    """Получает статистику из БД."""
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM messages")
    total_messages = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM topics")
    total_topics = cursor.fetchone()[0]
    cursor.execute("""
        SELECT t.title, COUNT(m.id) as msg_count
        FROM topics t
        LEFT JOIN messages m ON t.telegram_id = m.topic_id
        GROUP BY t.id
        ORDER BY msg_count DESC
        LIMIT 1
    """)
    most_active_topic_row = cursor.fetchone()
    most_active_topic = most_active_topic_row[0] if most_active_topic_row else "Нет тем"
    return total_messages, total_topics, most_active_topic

def get_topics(conn, ranking_method="by_messages", config=None):
    """Получает список тем из БД."""
    cursor = conn.cursor()
    if ranking_method == "by_messages":
        cursor.execute("""
            SELECT t.telegram_id, t.title, t.icon_emoji, COUNT(m.id) as msg_count
            FROM topics t
            LEFT JOIN messages m ON t.telegram_id = m.topic_id
            GROUP BY t.id
            ORDER BY msg_count DESC
        """)
    elif ranking_method == "alphabetical":
        cursor.execute("""
            SELECT t.telegram_id, t.title, t.icon_emoji, COUNT(m.id) as msg_count
            FROM topics t
            LEFT JOIN messages m ON t.telegram_id = m.topic_id
            GROUP BY t.id
            ORDER BY t.title ASC
        """)
    else:
        print(f"[WARNING] Метод сортировки '{ranking_method}' не реализован, используется 'by_messages'")
        return get_topics(conn, "by_messages", config)
    rows = cursor.fetchall()
    topics = []
    config_icon_map = {}
    if config and 'topic_icons' in config:
        config_icon_map = config['topic_icons']
    for row in rows:
        topic_telegram_id = row[0]
        topic_db_icon = row[2]
        final_icon = topic_db_icon
        if final_icon is None:
            final_icon = config_icon_map.get(topic_telegram_id)
        topics.append({
            'id': topic_telegram_id,
            'title': row[1],
            'icon_emoji': final_icon or '',
            'message_count': row[3]
        })
    print(f"[DEBUG] Найдено тем: {len(topics)}")
    return topics

def get_topic_info(conn, topic_telegram_id, config=None):
    """Получает основную информацию о теме."""
    cursor = conn.cursor()
    cursor.execute("""
        SELECT title, icon_emoji, COUNT(m.id) as total_messages,
               MIN(m.timestamp) as first_message_time,
               MAX(m.timestamp) as last_message_time
        FROM topics t
        LEFT JOIN messages m ON t.telegram_id = m.topic_id
        WHERE t.telegram_id = ?
        GROUP BY t.id
    """, (topic_telegram_id,))
    row = cursor.fetchone()
    if row:
        topic_db_icon = row[1]
        final_icon = topic_db_icon
        if final_icon is None and config and 'topic_icons' in config:
            final_icon = config['topic_icons'].get(topic_telegram_id)
        return {
            'id': topic_telegram_id,
            'title': row[0],
            'icon_emoji': final_icon or '',
            'total_messages': row[2] or 0,
            'first_message_time': datetime.fromisoformat(row[3]).strftime('%Y-%m-%d %H:%M:%S') if row[3] else "N/A",
            'last_message_time': datetime.fromisoformat(row[4]).strftime('%Y-%m-%d %H:%M:%S') if row[4] else "N/A"
        }
    print(f"[DEBUG] Информация о теме {topic_telegram_id} не найдена в БД")
    return None

MESSAGE_COLUMNS = """
        m.telegram_id, m.text, m.timestamp, m.media_path, m.media_type, m.file_extension,
        u.username, u.first_name, u.last_name, u.avatar_path, m.reply_to_msg_id,
        m.media_skipped_size, m.grouped_id
"""


def _format_message_row(conn, row, config=None):
    """Превращает строку выборки в словарь для шаблонов."""
    config = config or {}
    privacy_config = config.get('ui', {}).get('privacy', {})
    is_anonymous_mode = privacy_config.get('mode', 'normal') == 'anonymous'
    anonymous_nickname = privacy_config.get('anonymous_nickname', 'Аноним')

    message_dict = {
        'id': row[0],
        'text': row[1],
        'timestamp': datetime.fromisoformat(row[2]).strftime('%Y-%m-%d %H:%M:%S'),
        'media_path': row[3],
        'media_type': row[4],
        'file_extension': row[5],
        'author_username': row[6],
        'author_first_name': row[7],
        'author_last_name': row[8],
        'author_avatar_path': row[9],
        'reply_to_msg_id': row[10],
        'media_skipped_size': row[11],
        'media_skipped_size_human': human_readable_size(row[11]) if row[11] else None,
        'grouped_id': row[12],
    }

    # --- АНОНИМИЗАЦИЯ ---
    if is_anonymous_mode:
        message_dict['author_username'] = None
        message_dict['author_first_name'] = anonymous_nickname
        message_dict['author_last_name'] = ''

    # --- ОБРАБОТКА ПУТЕЙ К МЕДИА ---
    if message_dict['media_path']:
        full_media_path = message_dict['media_path']
        # media_path в БД может быть абсолютным (media_dir в конфиге задан
        # абсолютным путём) — тогда отрезаем корень медиа, иначе относительным
        # вида "media/topics/..." — отрезаем префикс "media/".
        media_root = (config or {}).get('storage', {}).get('media_dir', 'media')
        if os.path.isabs(full_media_path):
            rel_path = os.path.relpath(full_media_path, media_root)
        elif full_media_path.startswith('media/'):
            rel_path = full_media_path[6:]
        else:
            rel_path = full_media_path

        # Оригинал всегда в original/
        message_dict['media_original_path'] = f"media/original/{rel_path}"

        # Миниатюра — ТОЛЬКО для фото, и с суффиксом .thumb
        if message_dict['media_type'] == 'photo':
            dir_part = os.path.dirname(rel_path)
            file_part = os.path.basename(rel_path)
            stem = os.path.splitext(file_part)[0]
            ext = os.path.splitext(file_part)[1]
            thumb_file = f"{stem}.thumb{ext}"
            if dir_part:
                thumb_rel_path = os.path.join(dir_part, thumb_file)
            else:
                thumb_rel_path = thumb_file
            message_dict['media_thumbnail_path'] = f"media/thumbs/{thumb_rel_path}"
        else:
            message_dict['media_thumbnail_path'] = None

        file_size_bytes = get_file_size_by_path(conn, full_media_path)
        message_dict['file_size_bytes'] = file_size_bytes
        message_dict['file_size_human'] = human_readable_size(file_size_bytes) if file_size_bytes else None

        # Вес превью: файл уже лежит в output (копирование идёт до рендера).
        thumb_size = None
        thumb_rel = message_dict.get('media_thumbnail_path')
        if thumb_rel:
            output_dir = config.get('storage', {}).get('output_dir', 'output')
            thumb_abs = os.path.join(output_dir, thumb_rel)
            if os.path.exists(thumb_abs):
                thumb_size = os.path.getsize(thumb_abs)
        message_dict['thumb_size_bytes'] = thumb_size
        message_dict['thumb_size_human'] = human_readable_size(thumb_size) if thumb_size else None
    else:
        message_dict['media_original_path'] = None
        message_dict['media_thumbnail_path'] = None
        message_dict['file_size_bytes'] = None
        message_dict['file_size_human'] = None
        message_dict['thumb_size_bytes'] = None
        message_dict['thumb_size_human'] = None

    # --- ВЫРЕЗАЕМ МУСОР (реклама, призывы подписаться) ---
    filters_cfg = (config or {}).get('filters', {}) or {}
    message_dict['text'] = clean_text(
        message_dict['text'],
        load_rules(filters_cfg.get('file') or ''),
        filters_cfg.get('remove_separators', True),
    )

    # --- ПРЕОБРАЗОВАНИЕ ТЕКСТА В HTML ---
    message_dict['text'] = html_converter.convert(message_dict['text'])
    return message_dict


def get_album_messages(conn, topic_telegram_id, grouped_id, config=None):
    """Все сообщения одного альбома (фото + видео + файлы) по порядку."""
    if not grouped_id:
        return []
    rows = conn.execute(f"""
        SELECT {MESSAGE_COLUMNS}
        FROM messages m
        JOIN users u ON m.user_id = u.telegram_id
        WHERE m.topic_id = ? AND m.grouped_id = ?
        ORDER BY m.telegram_id
    """, (topic_telegram_id, grouped_id)).fetchall()
    return [_format_message_row(conn, row, config) for row in rows]


def get_messages_for_topic(conn, topic_telegram_id, order="newest_first", page=1, per_page=50, config=None):
    """Получает сообщения для конкретной темы с пагинацией и сортировкой."""
    cursor = conn.cursor()
    offset = (page - 1) * per_page
    order_sql = "DESC" if order == "newest_first" else "ASC"
    query = f"""
        SELECT {MESSAGE_COLUMNS}
        FROM messages m
        JOIN users u ON m.user_id = u.telegram_id
        WHERE m.topic_id = ?
        ORDER BY m.timestamp {order_sql}
        LIMIT ? OFFSET ?
    """
    cursor.execute(query, (topic_telegram_id, per_page, offset))
    messages = [_format_message_row(conn, row, config) for row in cursor.fetchall()]

    print(f"[DEBUG] Найдено сообщений для темы {topic_telegram_id}, страница {page}: {len(messages)}")
    return messages

def get_total_message_pages_for_topic(conn, topic_telegram_id, per_page=50):
    """Получает общее количество страниц для сообщений в теме."""
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM messages WHERE topic_id = ?", (topic_telegram_id,))
    total_count = cursor.fetchone()[0]
    pages = math.ceil(total_count / per_page) if per_page > 0 else 0
    print(f"[DEBUG] Всего сообщений для темы {topic_telegram_id}: {total_count}, страниц при {per_page} на странице: {pages}")
    return pages
