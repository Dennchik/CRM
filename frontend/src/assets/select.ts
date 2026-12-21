import Collapse from './collapse.js';

export class CustomSelect {
   constructor(element, options = {}) {
      if (!element) return;

      this.container = element;
      this.options = options;

      this.initDOM();

      if (!this.button || !this.dropdown) return;

      // Инициализируем Collapse
      this.collapse = new Collapse(this.dropdown, options.duration || 150);

      this.bindEvents();
      this.checkInitialState();

      // Регистрируем экземпляр select
      if (!window._activeSelects) {
         window._activeSelects = [];
      }

      if (!window._activeSelects.includes(this)) {
         window._activeSelects.push(this);
      }
   }

   initDOM() {
      this.button = this.container.querySelector(
         '.select-button, .select__button'
      );

      // Открытый список вынесен в body — сохраняем прежнюю ссылку.
      this.dropdown =
         this.container.querySelector('._collapse') || this.dropdown || null;

      this.valueSpan = this.container.querySelector(
         '.material-select__select-value'
      );

      this.hiddenInput = this.container.querySelector(
         '#material_id, #roll_id, .select__value, input[type="hidden"]'
      );

      this.searchInput = this.container.querySelector(
         '.material-select__select-search-input, .select__search'
      );

      this.searchClear = this.container.querySelector(
         '.material-select__select-search-clear, .select__search-clear'
      );

      this.emptyMsg = this.container.querySelector(
         '.material-select__select-empty, .select__empty'
      );

      this.optionsList = Array.from(
         this.container.querySelectorAll(
            '.material-select__select-option, .select__item'
         )
      );
   }

   bindEvents() {
      // Клик по кнопке
      this.button.addEventListener('click', (e) => {
         e.preventDefault();
         e.stopPropagation();

         if (!this.isOpen()) {
            CustomSelect.closeAllExcept(this);
         }

         this.toggle();
      });

      // Закрытие при клике вне select
      document.addEventListener('click', (e) => {
         // Список может быть вынесен в body — он тоже «внутри».
         if (
            !this.container.contains(e.target) &&
            !this.dropdown.contains(e.target) &&
            this.isOpen()
         ) {
            this.hide();
         }
      });

      // Закрытие по Escape
      document.addEventListener('keydown', (e) => {
         if (e.key === 'Escape' && this.isOpen()) {
            this.hide();
            this.button.focus();
         }
      });

      this.bindOptionsEvents();

      this.searchInput?.addEventListener('input', (e) => {
         this.handleSearch(e.target.value);
      });

      this.searchClear?.addEventListener('click', () => {
         this.resetSearch(true);
      });
   }

   bindOptionsEvents() {
      this.optionsList.forEach((option) => {
         option.onclick = () => {
            this.selectOption(option);
         };
      });
   }

   isOpen() {
      return this.dropdown?.classList.contains('_show');
   }

   toggle() {
      // Открытие/закрытие идёт через show/hide: там позиционирование.
      if (this.isOpen()) {
         this.hide();
      } else {
         this.show();
      }
   }

   /**
    * Ставит список под кнопкой в координатах окна.
    *
    * На время открытия список переносится в body: внутри модального
    * окна (у него transform) и блоков с прокруткой он иначе обрезается
    * и позиционируется от предка, а не от окна.
    */
   positionDropdown() {
      // Сначала вынимаем список из потока: пока он прицеплен к body
      // обычным блоком, страница может получить/потерять вертикальный
      // скроллбар, и бокс кнопки меняется на его ширину — замер до
      // фиксации даст устаревшие координаты.
      this.dropdown.style.position = 'fixed';

      const rect = this.button.getBoundingClientRect();
      const maxHeight =
         parseFloat(getComputedStyle(this.dropdown).maxHeight) || 280;
      const spaceBelow = window.innerHeight - rect.bottom;

      this.dropdown.style.width = `${rect.width}px`;
      this.dropdown.style.left = `${rect.left}px`;

      // Снизу не помещается, а сверху места больше — раскрываем вверх.
      if (spaceBelow < maxHeight && rect.top > spaceBelow) {
         this.dropdown.style.top = 'auto';
         this.dropdown.style.bottom = `${window.innerHeight - rect.top}px`;
      } else {
         this.dropdown.style.bottom = 'auto';
         this.dropdown.style.top = `${rect.bottom}px`;
      }
   }

   /**
    * Переносит список в body, запомнив его место в разметке.
    */
   detachDropdown() {
      if (this.dropdownHome) {
         return;
      }

      this.dropdownHome = {
         parent: this.dropdown.parentElement,
         next: this.dropdown.nextSibling,
      };

      document.body.appendChild(this.dropdown);
   }

   /**
    * Возвращает список на место и снимает заданные координаты.
    */
   attachDropdown() {
      if (this.dropdownHome) {
         this.dropdownHome.parent?.insertBefore(
            this.dropdown,
            this.dropdownHome.next
         );

         this.dropdownHome = null;
      }

      ['position', 'top', 'bottom', 'left', 'width'].forEach((name) => {
         this.dropdown.style[name] = '';
      });
   }

   show() {
      this.detachDropdown();
      this.positionDropdown();

      this.reposition = () => this.positionDropdown();

      window.addEventListener('scroll', this.reposition, true);
      window.addEventListener('resize', this.reposition);

      this.collapse.show();
      this.updateAria(true);

      this.scheduleInitialAlign();
   }

   /**
    * Повторно выравнивает список на ближайших кадрах: бокс кнопки
    * доезжает до финального состояния после клика (переходы, фокус),
    * и первый замер может быть устаревшим.
    */
   scheduleInitialAlign() {
      if (this.alignFrame) {
         cancelAnimationFrame(this.alignFrame);
      }

      this.alignFrame = requestAnimationFrame(() => {
         this.positionDropdown();

         this.alignFrame = requestAnimationFrame(() => {
            this.alignFrame = null;

            if (this.isOpen()) {
               this.positionDropdown();
            }
         });
      });
   }

   hide() {
      if (this.alignFrame) {
         cancelAnimationFrame(this.alignFrame);
         this.alignFrame = null;
      }

      if (this.reposition) {
         window.removeEventListener('scroll', this.reposition, true);
         window.removeEventListener('resize', this.reposition);

         this.reposition = null;
      }

      this.collapse.hide();
      this.updateAria(false);

      // Возврат на место — после анимации закрытия.
      setTimeout(() => this.attachDropdown(), this.collapse.duration);
   }

   updateAria(state = null) {
      const isOpen = state !== null ? state : !this.isOpen();

      this.button.setAttribute('aria-expanded', isOpen ? 'true' : 'false');
   }

   selectOption(option, triggerEvent = true) {
      const value = option ? option.dataset.value || '' : '';

      const label = option
         ? option.textContent.trim()
         : this.options.placeholder || 'Выберите материал';

      if (this.hiddenInput) {
         this.hiddenInput.value = value;
      }

      if (this.button && 'value' in this.button) {
         this.button.value = label;
      }

      if (this.valueSpan) {
         this.valueSpan.textContent = label;
      }

      this.optionsList.forEach((item) => {
         const isSelected = item === option;

         item.classList.toggle('_selected', isSelected);

         item.setAttribute('aria-selected', isSelected ? 'true' : 'false');
      });

      this.resetSearch();
      this.hide();

      if (triggerEvent) {
         this.container.dispatchEvent(
            new CustomEvent('select:change', {
               bubbles: true,
               detail: {
                  value,
                  option,
               },
            })
         );
      }
   }

   handleSearch(query) {
      const cleanQuery = query.trim().toLowerCase();

      if (this.searchClear) {
         this.searchClear.hidden = !cleanQuery;
      }

      if (!cleanQuery) {
         this.resetSearchDisplay();
         return;
      }

      const parts = cleanQuery.match(/[a-zа-яё]+|\d+/gi) || [];

      let visibleCount = 0;

      this.optionsList.forEach((option) => {
         const text = option.textContent.trim().toLowerCase();

         const match = parts.every((part) => text.includes(part));

         option.style.display = match ? '' : 'none';

         if (match) {
            visibleCount++;
         }
      });

      if (this.emptyMsg) {
         this.emptyMsg.hidden = visibleCount > 0;
      }
   }

   resetSearch(focusInput = false) {
      if (this.searchInput) {
         this.searchInput.value = '';
      }

      if (this.searchClear) {
         this.searchClear.hidden = true;
      }

      this.resetSearchDisplay();

      if (focusInput) {
         this.searchInput?.focus();
      }
   }

   resetSearchDisplay() {
      this.optionsList.forEach((option) => {
         option.style.display = '';
      });

      if (this.emptyMsg) {
         this.emptyMsg.hidden = true;
      }
   }

   checkInitialState() {
      if (!this.hiddenInput?.value) {
         return;
      }

      const selected = this.optionsList.find(
         (option) => option.dataset.value === this.hiddenInput.value
      );

      if (selected) {
         this.selectOption(selected, false);
      }
   }

   refresh() {
      this.initDOM();
      this.bindOptionsEvents();
   }

   static closeAllExcept(currentSelect) {
      if (!window._activeSelects) {
         return;
      }

      window._activeSelects.forEach((select) => {
         if (select !== currentSelect && select.isOpen()) {
            select.hide();
         }
      });
   }
}

/**
 * Экземпляр CustomSelect контейнера.
 *
 * @param {HTMLElement|null} container Контейнер селекта.
 * @returns {Object|null}
 */
export function selectInstance(container) {
   return (window._activeSelects || []).find(
      (select) => select.container === container
   );
}

/**
 * Ставит значение в кастомный селект: скрытое поле, подпись кнопки
 * и отметку выбранного варианта (если вариант найден в списке).
 *
 * @param {HTMLElement|null} container Контейнер селекта (.select).
 * @param {string} value Значение ('' — без выбора).
 * @param {string|null} label Подпись (иначе текст варианта или placeholder).
 * @param {string|null} placeholder Подпись без выбора.
 */
export function setSelectValue(
   container,
   value,
   label = null,
   placeholder = null
) {
   if (!container) {
      return;
   }

   const hidden = container.querySelector('.select__value');

   if (hidden) {
      hidden.value = value;
   }

   const option = container.querySelector(
      `.select__item[data-value="${CSS.escape(String(value))}"]`
   );

   container.querySelectorAll('.select__item[data-value]').forEach((item) => {
      const selected = item === option;

      item.classList.toggle('_selected', selected);
      item.setAttribute('aria-selected', selected ? 'true' : 'false');
   });

   const text =
      label ??
      (option ? option.textContent.trim() : null) ??
      placeholder ??
      container.dataset.placeholder ??
      '—';

   const textSpan = container.querySelector('.select__button-text');

   if (textSpan) {
      textSpan.textContent = text;
   }

   // Выбор по опции даёт побочные эффекты CustomSelect (сброс поиска);
   // прямая установка их не требует.
}

/**
 * Перестраивает варианты кастомного селекта из списка.
 *
 * @param {HTMLElement|null} container Контейнер селекта (.select).
 * @param {Array} options Варианты списка: объекты со свойствами value, label, search, attrs.
 * @param {Object} [state] Начальное состояние.
 * @param {string} [state.selected] Выбранное значение.
 * @param {string} [state.placeholder] Подпись без выбора.
 */
export function renderSelectOptions(container, options, state = {}) {
   if (!container) {
      return;
   }

   const dropdown = container.querySelector('.select__dropdown');

   if (!dropdown) {
      return;
   }

   dropdown
      .querySelectorAll('.select__item[data-value]')
      .forEach((item) => item.remove());

   const emptyItem = dropdown.querySelector('.select__empty');

   options.forEach((option) => {
      const item = document.createElement('button');

      item.type = 'button';
      item.className = 'material-select__select-option select__item';
      item.setAttribute('role', 'option');
      item.dataset.value = String(option.value ?? '');

      if (option.search !== undefined) {
         item.dataset.search = String(option.search);
      }

      Object.entries(option.attrs ?? {}).forEach(([name, value]) => {
         item.dataset[name] = String(value ?? '');
      });

      item.textContent = option.label ?? '';

      dropdown.insertBefore(item, emptyItem ?? null);
   });

   const instance = selectInstance(container);

   instance?.refresh();
   instance?.resetSearchDisplay();

   setSelectValue(
      container,
      state.selected ?? '',
      null,
      state.placeholder ?? null
   );
}

export function initSelects(container = document) {
   const selects = container.querySelectorAll('.select, .material-select');

   // Мёртвые экземпляры (модалка закрыта, контент заменён) держат
   // document-слушатели и мешают closeAllExcept — вычищаем их.
   if (window._activeSelects) {
      window._activeSelects = window._activeSelects.filter((select) => {
         if (document.contains(select.container)) {
            return true;
         }

         // Контейнера больше нет — убираем вынесенный в body список.
         select.dropdown?.remove();

         return false;
      });
   }

   return Array.from(selects).map((element) => {
      // Повторная инициализация даёт двойной toggle (селект «сразу
      // закрывается») — пропускаем уже инициализированные.
      if (element.dataset.selectInitialized) {
         return null;
      }

      element.dataset.selectInitialized = 'true';

      return new CustomSelect(element);
   });
}
