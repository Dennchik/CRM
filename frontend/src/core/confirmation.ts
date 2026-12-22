import { shallowRef } from 'vue';

export interface ConfirmationRequest {
   message: string;
   title: string;
   confirmLabel: string;
   tone: 'default' | 'danger';
}

interface PendingConfirmation extends ConfirmationRequest {
   resolve: (confirmed: boolean) => void;
}

export const activeConfirmation = shallowRef<PendingConfirmation | null>(null);
const confirmationQueue: PendingConfirmation[] = [];

export function confirmAction(
   message: string,
   options: Partial<Omit<ConfirmationRequest, 'message'>> = {}
): Promise<boolean> {
   return new Promise((resolve) => {
      confirmationQueue.push({
         message,
         title: options.title ?? 'Подтвердите действие',
         confirmLabel: options.confirmLabel ?? 'Подтвердить',
         tone: options.tone ?? 'default',
         resolve,
      });
      activeConfirmation.value ??= confirmationQueue.shift() ?? null;
   });
}

export function answerConfirmation(confirmed: boolean) {
   const current = activeConfirmation.value;
   if (!current) return;
   activeConfirmation.value = confirmationQueue.shift() ?? null;
   current.resolve(confirmed);
}
