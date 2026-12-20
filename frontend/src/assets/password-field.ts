/**
 * Поля пароля: маскировка символов и кнопка-переключатель видимости.
 *
 * Модуль дополняет поле с атрибутом data-password-input: находит или создаёт
 * обёртку .password-field и добавляет кнопку с иконкой состояния.
 * Поля PrimeVue Password (.p-password) пропускаются, потому что у них
 * уже есть собственный переключатель.
 */

const VISIBLE_ICON = 'icon-eye';
const HIDDEN_ICON = 'icon-eye-hidden';

/**
 * Устанавливает иконку и подпись кнопки по состоянию поля.
 */
function applyState(toggle: HTMLButtonElement, input: HTMLInputElement): void {
   const visible = input.type === 'text';
   const icon = toggle.querySelector<HTMLElement>('[data-password-icon]');

   if (!icon) {
      return;
   }

   icon.classList.toggle(VISIBLE_ICON, visible);
   icon.classList.toggle(HIDDEN_ICON, !visible);

   toggle.title = visible ? 'Скрыть пароль' : 'Показать пароль';
   toggle.setAttribute('aria-label', toggle.title);
}

/**
 * Возвращает обёртку .password-field, создавая её при необходимости.
 */
function ensureField(input: HTMLInputElement): HTMLElement {
   const existing = input.closest<HTMLElement>('[data-password-container]');

   if (existing) {
      return existing;
   }

   const field = document.createElement('div');

   field.className = 'password-field';
   field.dataset.passwordContainer = '';
   input.before(field);
   field.append(input);

   return field;
}

/**
 * Добавляет кнопку-переключатель к одному полю пароля.
 */
export function enhancePasswordField(input: HTMLInputElement): void {
   // Поле PrimeVue Password уже имеет собственный переключатель.
   if (input.closest('[data-prime-password]')) {
      return;
   }

   const field = ensureField(input);
   const existingToggle = field.querySelector<HTMLButtonElement>('[data-password-toggle]');

   if (existingToggle) {
      applyState(existingToggle, input);
      return;
   }

   const toggle = document.createElement('button');

   toggle.type = 'button';
   toggle.className = 'password-field__toggle';
   toggle.dataset.passwordToggle = '';
   toggle.innerHTML = `<i class="icon ${HIDDEN_ICON}" data-password-icon aria-hidden="true"></i>`;

   toggle.addEventListener('click', () => {
      input.type = input.type === 'password' ? 'text' : 'password';

      applyState(toggle, input);
   });

   field.append(toggle);
   applyState(toggle, input);
}

/**
 * Инициализирует все поля пароля внутри указанного корня.
 */
export function initPasswordFields(root: ParentNode = document): void {
   root.querySelectorAll<HTMLInputElement>('[data-password-input]').forEach(enhancePasswordField);
}
