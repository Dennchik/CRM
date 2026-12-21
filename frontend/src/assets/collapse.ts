interface CollapseOptions {
   duration?: number;
   easing?: string;
   classes?: Partial<{ show: string; collapse: string; collapsing: string }>;
}

export default class Collapse {
   readonly duration: number;
   readonly easing: string;
   readonly classes: { show: string; collapse: string; collapsing: string };
   private animation: Animation | null = null;
   private expanded: boolean;

   constructor(readonly target: HTMLElement, options: number | CollapseOptions = {}) {
      const config = typeof options === 'number' ? { duration: options } : options;
      this.duration = Math.max(0, config.duration ?? 150);
      this.easing = config.easing ?? 'ease';
      this.classes = { show: '_show', collapse: '_collapse', collapsing: 'collapsing', ...config.classes };
      this.expanded = !target.hidden && target.classList.contains(this.classes.show);
      this.finish();
   }

   isOpen() {
      return this.expanded;
   }

   private finish() {
      this.target.classList.remove(this.classes.collapsing);
      this.target.classList.add(this.classes.collapse);
      this.target.classList.toggle(this.classes.show, this.expanded);
      this.target.hidden = !this.expanded;
      this.target.inert = !this.expanded;
   }

   private transition(expanded: boolean) {
      if (this.expanded === expanded) return;
      const el = this.target;
      const start = el.hidden ? 0 : el.getBoundingClientRect().height;
      this.animation?.cancel();
      this.animation = null;
      this.expanded = expanded;
      el.hidden = false;
      el.inert = !expanded;
      el.classList.remove(this.classes.collapse);
      el.classList.toggle(this.classes.show, expanded);
      el.classList.add(this.classes.collapsing);
      const end = expanded ? el.getBoundingClientRect().height : 0;
      if (!this.duration || window.matchMedia('(prefers-reduced-motion: reduce)').matches || !el.animate) {
         this.finish();
         return;
      }
      const animation = el.animate([{ height: `${start}px` }, { height: `${end}px` }], {
         duration: this.duration,
         easing: this.easing,
      });
      this.animation = animation;
      animation.onfinish = () => {
         if (this.animation !== animation) return;
         this.animation = null;
         this.finish();
      };
   }

   show() { this.transition(true); }
   hide() { this.transition(false); }
   toggle() { this.transition(!this.expanded); }

   destroy() {
      this.animation?.cancel();
      this.animation = null;
      this.expanded = false;
      this.finish();
   }
}
