# Используемые переменные для удобства
# Путь к PHP можно переопределить: make PHP=/path/to/php migrate
PHP ?= D:/OSPanel/modules/php/PHP_8.4/php.exe
COMPOSER = composer
PHPUNIT = ./vendor/bin/phpunit

# Python виртуального окружения backend; можно переопределить: make migrate PYTHON=python
ifeq ($(OS),Windows_NT)
PYTHON ?= .venv/Scripts/python.exe
else
PYTHON ?= .venv/bin/python
endif

# Цель по умолчанию, которая выполняется при простом вызове `make`
.DEFAULT_GOAL := help

# Запуск миграций базы данных
.PHONY: migrate
migrate: ## Применить миграции Alembic к настроенной базе данных
	cd backend && $(PYTHON) -m alembic upgrade head

# Проверка синтаксиса всех PHP-файлов или конкретной папки (например, app): C:/msys64/usr/bin/find app -name "*.php"
lint:
	C:/msys64/usr/bin/find . -name "*.php" -not -path "./vendor/*" -print0 | C:/msys64/usr/bin/xargs -0 -n1 $(PHP) -l

# Очистка временных файлов и директории vendor
clean:
	rm -rf vendor
	rm -rf .phpunit.result.cache

# Помощь: выводит список доступных команд
help:
	@echo "Доступные команды:"
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-15s\033[0m %s\n", $$1, $$2}'
