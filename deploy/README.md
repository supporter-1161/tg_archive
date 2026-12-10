# Стенд для VPS: только статика

Образ содержит один nginx и конфиг — 48 МБ. Содержимое сайта в образ **не**
запекается, оно лежит рядом и монтируется в контейнер. Поэтому обновление архива
не требует пересборки:

```
рабочий АРМ: sync -> generate -> rsync output/ -> VPS:./site/
VPS:         nginx отдаёт новые файлы сразу, ничего не перезапуская
```

## Первый запуск на VPS

```bash
# 1. каталог для контента
mkdir -p site

# 2. залить статику с рабочей машины (только output/, ничего лишнего)
rsync -az --delete --info=progress2 \
  /home/k304/source/tg-archive/output/ user@vps:/srv/tg-archive/site/

# 3. на VPS
cd /srv/tg-archive
docker compose up -d --build
curl -I http://127.0.0.1:8080/
```

Дальше обновление — только пункт 2. Перезапускать контейнер не нужно.

## Если не хочется собирать на VPS

```bash
# на рабочей машине
docker build -t tg-archive-web:1.0 deploy
docker save tg-archive-web:1.0 | gzip | ssh user@vps 'gunzip | docker load'
# на VPS: заменить в compose build: на image: tg-archive-web:1.0
```

## Что внутри по безопасности

- процесс работает под uid 101 (nginx), не от root; `cap_drop: ALL`;
- корневая ФС `read_only`, писать можно только в `/tmp` (tmpfs 16 МБ);
- `no-new-privileges`, `mem_limit 256m`;
- `server_tokens off` — версия nginx не отдаётся;
- CSP `script-src 'none'` (JS на сайте нет вообще), `X-Frame-Options: DENY`,
  `Referrer-Policy: no-referrer`, `Permissions-Policy`;
- логи без IP и без query string;
- HTML отдаётся с `Cache-Control: no-cache`, CSS/медиа — 7 дней.

## Наружу порт не открываем

`ports: 127.0.0.1:8080` — снаружи в контейнер попадает только reverse-proxy
(Caddy/nginx с TLS на хосте) или I2P-туннель. При выставлении в клирнет добавить
там HSTS и редирект с http на https — в контейнере это делать не нужно.

## Чего тут нет

Поиска. `/search` — отдельный сервис (Flask + Manticore), его деплой решается
отдельно; этот образ отдаёт только готовые HTML/CSS/медиа.
