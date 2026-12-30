// Количества приходят десятичными строками: Number теряет точность больших значений.
export function formatStockQuantity(value: string): string {
   const match = /^(-?)(\d+)(?:\.(\d+))?$/.exec(value);
   if (!match) return value;
   const [, sign, integer = '', fraction = ''] = match;
   const decimal = fraction.replace(/0+$/, '');
   return `${sign}${integer.replace(/\B(?=(\d{3})+(?!\d))/g, '\u00a0')}${decimal ? `,${decimal}` : ''}`;
}

export function isStockUuid(value: string): boolean {
   return /^[\da-f]{8}-[\da-f]{4}-[\da-f]{4}-[\da-f]{4}-[\da-f]{12}$/i.test(value);
}

export function movementLabel(quantity: string, reverses: string | null): string {
   if (reverses) return 'Сторно';
   return quantity.startsWith('-') ? 'Списание' : 'Поступление';
}
