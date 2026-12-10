# Образ ТОЛЬКО для отдачи статики. Содержимое сайта в образ не запекается —
# оно монтируется в /usr/share/nginx/html, поэтому обновление архива
# не требует пересборки: залил файлы, nginx сразу отдаёт новое.
#
# Тег фиксированный: nginx:alpine/latest однажды принесёт сюрприз.
FROM nginxinc/nginx-unprivileged:1.27-alpine

LABEL org.opencontainers.image.title="tg-archive static site" \
      org.opencontainers.image.description="Статический архив Telegram: nginx без root, read-only" \
      org.opencontainers.image.licenses="MIT"

# Наш конфиг: security-заголовки, gzip, кеш статики, порт 8080 (непривилегированный).
COPY nginx.conf /etc/nginx/nginx.conf

EXPOSE 8080

# healthcheck держим в compose: так проще менять без пересборки.
