import Collapse from './collapse';

interface SelectOptions {
   duration?: number;
   onOpenChange?: (open: boolean) => void;
}

const activeSelects = new Set<CustomSelect>();

// Vue owns the options and selected value. The controller owns the popup lifecycle.
export class CustomSelect {
   private readonly collapse: Collapse;
   private readonly listeners = new AbortController();
   private readonly observer: ResizeObserver;
   private frame: number | null = null;

   constructor(
      readonly container: HTMLElement,
      readonly button: HTMLButtonElement,
      readonly dropdown: HTMLElement,
      private readonly options: SelectOptions = {},
   ) {
      this.collapse = new Collapse(dropdown, options.duration ?? 150);
      const { signal } = this.listeners;
      document.addEventListener('pointerdown', this.onOutside, { signal });
      document.addEventListener('focusin', this.onOutside, { signal });
      window.addEventListener('scroll', this.schedulePosition, { capture: true, signal });
      window.addEventListener('resize', this.schedulePosition, { signal });
      this.observer = new ResizeObserver(this.schedulePosition);
      this.observer.observe(container);
      activeSelects.add(this);
   }

   private onOutside = (event: Event) => {
      if (!this.isOpen() || !(event.target instanceof Node)) return;
      if (!this.container.contains(event.target) && !this.dropdown.contains(event.target)) this.hide();
   };

   isOpen() { return this.collapse.isOpen(); }

   positionDropdown() {
      const rect = this.container.getBoundingClientRect();
      const width = document.documentElement.clientWidth;
      const height = document.documentElement.clientHeight;
      if (rect.bottom <= 0 || rect.top >= height || rect.right <= 0 || rect.left >= width) {
         if (this.isOpen()) this.hide();
         return false;
      }

      const gap = 4;
      const below = height - rect.bottom - gap;
      const above = rect.top - gap;
      const upward = below < 280 && above > below;
      const popupWidth = Math.min(rect.width, width);
      const style = this.dropdown.style;
      style.position = 'fixed';
      style.width = `${popupWidth}px`;
      style.left = `${Math.max(0, Math.min(rect.left, width - popupWidth))}px`;
      style.maxHeight = `${Math.max(0, Math.min(280, upward ? above : below))}px`;
      style.top = upward ? 'auto' : `${rect.bottom + gap}px`;
      style.bottom = upward ? `${height - rect.top + gap}px` : 'auto';
      return true;
   }

   private schedulePosition = () => {
      if (!this.isOpen() || this.frame !== null) return;
      this.frame = requestAnimationFrame(() => {
         this.frame = null;
         if (this.isOpen()) this.positionDropdown();
      });
   };

   show() {
      if (this.isOpen() || this.button.disabled || !this.positionDropdown()) return;
      CustomSelect.closeAllExcept(this);
      this.collapse.show();
      this.button.setAttribute('aria-expanded', 'true');
      this.options.onOpenChange?.(true);
      this.schedulePosition();
   }

   hide() {
      if (!this.isOpen()) return;
      this.collapse.hide();
      this.button.setAttribute('aria-expanded', 'false');
      this.options.onOpenChange?.(false);
   }

   toggle() {
      if (this.isOpen()) {
         this.hide();
      } else {
         this.show();
      }
   }

   destroy() {
      this.listeners.abort();
      this.observer.disconnect();
      if (this.frame !== null) cancelAnimationFrame(this.frame);
      this.collapse.destroy();
      activeSelects.delete(this);
   }

   static closeAllExcept(currentSelect: CustomSelect) {
      activeSelects.forEach((select) => {
         if (select !== currentSelect) select.hide();
      });
   }
}

export function selectInstance(container: HTMLElement | null) {
   return [...activeSelects].find((select) => select.container === container);
}
