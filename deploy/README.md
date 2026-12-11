# Деплой на VPS: только статика

Образ = один nginx (48 МБ) с жёстким конфигом. Контент лежит рядом и монтируется,
поэтому обновление архива не требует пересборки: залил файлы — сайт сразу новый.

Схема:

```
рабочий АРМ: tg_archive.py sync -> generate -> rsync output/ -> VPS:/srv/tg-archive/site/
VPS:         nginx (read-only, uid 101) отдаёт site/, спереди reverse-proxy с TLS
```

## 1. Подготовка VPS (один раз)

```bash
ssh user@vps
sudo mkdir -p /srv/tg-archive/site
sudo chown -R "$USER":"$USER" /srv/tg-archive
docker --version && docker compose version   # нужен compose v2
```

## 2. Скопировать файлы стенда с рабочей машины

```bash
# на рабочем АРМе, из корня проекта
rsync -av deploy/ user@vps:/srv/tg-archive/
```

На VPS окажутся только `Dockerfile`, `nginx.conf`, `docker-compose.yml`,
`publish.sh`, `README.md`. Код архива, база, сессия Telegram и config.yaml
на VPS не попадают.

## 3. Залить статику

```bash
# на рабочем АРМе
VPS=user@vps SITE=/srv/tg-archive/site ./deploy/publish.sh --dry-run   # что поедет
VPS=user@vps SITE=/srv/tg-archive/site ./deploy/publish.sh
```

Первая заливка — около 3.5 ГБ, дальше инкрементально.

Права: nginx в контейнере работает под uid 101 и читает файлы как «остальные».
Если rsync создал их с umask 077 — поправить:

```bash
chmod -R a+rX /srv/tg-archive/site
```

## 4. Собрать и запустить

```bash
cd /srv/tg-archive
docker compose up -d --build
docker compose ps          # через ~10 секунд status = (healthy)
```

## 5. Проверить

```bash
curl -sI http://127.0.0.1:8080/ | head -12
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8080/topics/topic_14_page_1.html
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8080/media/thumbs/topics/14/2920.thumb.jpg
curl -s http://127.0.0.1:8080/healthz; echo

ss -tlnp | grep 8080      # должно быть 127.0.0.1:8080, не 0.0.0.0
du -sh /srv/tg-archive/site
```

Ожидаемое: `200`, в заголовках `Content-Security-Policy` с `script-src 'none'`,
`Cache-Control: no-cache` для HTML, `max-age=604800` для CSS.

## 6. Выставить наружу (TLS)

Порт 8080 слушает только localhost. Снаружи — reverse-proxy. Самый короткий
вариант — Caddy, сертификат сам:

```bash
sudo apt install caddy        # или dnf/pacman
# /etc/caddy/Caddyfile:
# archive.example.com {
#     encode gzip
#     reverse_proxy 127.0.0.1:8080
# }
sudo systemctl reload caddy
```

Фаервол:

```bash
sudo ufw allow 80,443/tcp
sudo ufw deny 8080
```

Если сайт идёт только в I2P — прокси не нужен, туннель смотрит на
`127.0.0.1:8080`.

## Обновление архива (каждый раз)

```bash
# на рабочем АРМе
./bin/python tg_archive.py sync --config config.yaml
./bin/python tg_archive.py generate --config config.yaml
VPS=user@vps SITE=/srv/tg-archive/site ./deploy/publish.sh
```

На VPS делать ничего не нужно: файлы подменяются, nginx отдаёт их сразу.

## Откат

Перед заливкой — мгновенный снимок на хардлинках (место не занимает):

```bash
cd /srv/tg-archive && cp -al site site.prev
```

Если после публикации что-то не так:

```bash
rsync -a --delete /srv/tg-archive/site.prev/ /srv/tg-archive/site/
```

Каталог `site` подменять целиком нельзя: bind-mount держится за его inode,
восстанавливаем содержимое.

## Диагностика

```bash
docker compose logs --tail=50 web      # логи без IP
docker compose restart web
docker stats --no-stream
df -h /srv                             # сайт ~3.5 ГБ + образ
docker system df                       # старые образы: docker image prune
```

## Если собирать на VPS не хочется

```bash
# на рабочей машине
docker build -t tg-archive-web:1.0 deploy
docker save tg-archive-web:1.0 | gzip | ssh user@vps 'gunzip | docker load'
# на VPS: заменить в compose build: . на image: tg-archive-web:1.0
```

Архитектуры должны совпадать: образ из `nginxinc/nginx-unprivileged` есть и под
amd64, и под arm64, но собранный на x86 не запустится на ARM-хосте.

## Что внутри по безопасности

- uid 101, `cap_drop: ALL`, `no-new-privileges`, `read_only`, tmpfs 16 МБ;
- `mem_limit 256m`, ротация логов 3×10 МБ;
- `server_tokens off`, CSP `script-src 'none'`, `X-Frame-Options: DENY`,
  `Referrer-Policy: no-referrer`, `Permissions-Policy`;
- логи без IP и без query string;
- снаружи доступен только reverse-proxy, контейнер — на 127.0.0.1.

## Чего тут нет

Поиска. `/search` — отдельный сервис (Flask + Manticore), его деплой решается
отдельно; этот образ отдаёт только готовые HTML/CSS/медиа.
