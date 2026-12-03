#!/usr/bin/env bash
set -o errexit

pip install -r requirements.txt
if [ -f package.json ] && [ ! -d node_modules ]; then
  npm install
fi
npm run build:tailwind
python manage.py collectstatic --no-input
python manage.py migrate
