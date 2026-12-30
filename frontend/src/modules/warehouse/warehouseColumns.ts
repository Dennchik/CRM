import type { DataTableColumn } from '@/components/data-table.types';

const pending = (
   key: string,
   label: string,
   reason = 'Эти данные пока не ведутся в складском учёте.'
): DataTableColumn => ({
   key,
   label,
   defaultVisible: false,
   unavailableReason: reason,
});
const optional = (key: string, label: string): DataTableColumn => ({
   key,
   label,
   defaultVisible: false,
});

export function documentColumns(kind: string): DataTableColumn[] {
   return [
      optional('id', 'ID'),
      { key: 'name', label: 'Название', sortable: true, locked: true },
      pending('basis_number', 'Номер документа основания'),
      optional('kind', 'Тип'),
      pending('basis_date', 'Дата документа основания'),
      { key: 'status', label: 'Статус', sortable: true },
      optional('created_at', 'Дата создания'),
      pending(
         'updated_at',
         'Дата изменения',
         'Дата последнего изменения пока не передаётся в список документов.'
      ),
      pending('status_changed_at', 'Дата изменения статуса'),
      pending('status_changed_by', 'Кем изменён статус'),
      pending('responsible', 'Ответственный'),
      optional('actor_id', 'Кем создан'),
      pending('modified_by', 'Кем изменён'),
      ...(kind === 'receipt'
         ? [pending('supplier', 'Поставщик')]
         : kind === 'issue'
           ? [pending('client', 'Клиент')]
           : []),
      pending(
         'amount',
         'Сумма',
         'Цены и денежные суммы складских документов пока не учитываются.'
      ),
      {
         key: 'warehouse',
         label: kind === 'transfer' ? 'Склад-отправитель' : 'Склады',
         sortable: true,
      },
      {
         key: 'target_warehouse',
         label: 'Склад-получатель',
         defaultVisible: kind === 'transfer',
      },
      { key: 'date', label: 'Дата документа', sortable: true },
      { key: 'lines', label: 'Строк', sortable: true },
      { key: 'comment', label: 'Комментарий', sortable: true },
      optional('posted_at', 'Дата проведения'),
      optional('posted_by', 'Кем проведён'),
      optional('version', 'Версия'),
   ];
}

export function catalogColumns(
   entity: 'warehouse' | 'product'
): DataTableColumn[] {
   const warehouse = entity === 'warehouse';
   const basics: DataTableColumn[] = [
      optional('id', 'ID'),
      {
         key: 'name',
         label: warehouse ? 'Склад' : 'Товар',
         locked: true,
         sortable: true,
      },
      { key: 'code', label: warehouse ? 'Код' : 'Артикул', sortable: true },
      {
         key: 'state',
         label: warehouse ? 'Статус' : 'Активность',
         sortable: true,
      },
      {
         key: 'detail',
         label: warehouse ? 'Адрес' : 'Ед. измерения',
         sortable: true,
      },
      optional('updated_at', 'Изменён'),
      optional('created_at', 'Создан'),
      optional('description', 'Детальное описание'),
   ];
   if (!warehouse)
      basics.push(
         pending('image', 'Картинка'),
         pending(
            'available',
            'Доступный остаток',
            'Остатки по складам доступны в разделе «Остатки». Итог по всему каталогу пока не рассчитывается.'
         ),
         pending('retail_price', 'Розничная цена'),
         pending('views', 'Количество показов'),
         pending('sort', 'Сорт.'),
         pending('symbolic_code', 'Символьный код'),
         pending('external_code', 'Внешний код'),
         pending('modified_by', 'Кем изменён'),
         pending('created_by', 'Кем создан'),
         pending('active_from', 'Начало активности'),
         pending('active_to', 'Окончание активности'),
         pending('first_display', 'Дата первого показа'),
         pending('preview', 'Описание для анонса'),
         pending('tags', 'Теги'),
         pending('elements', 'Элементов'),
         pending('sections', 'Подразделов'),
         pending('product_type', 'Тип товара'),
         pending('availability', 'Доступность'),
         pending(
            'reserved',
            'В резерве',
            'Резервы по складам доступны в разделе «Остатки». Итог по каталогу пока не рассчитывается.'
         ),
         pending(
            'quantitative',
            'Количественный учёт',
            'Количественный учёт включён для всех складских товаров; отдельного переключателя пока нет.'
         ),
         pending('purchase_when_missing', 'Покупка при отсутствии'),
         pending('weight', 'Вес (грамм)'),
         pending('width', 'Ширина (мм)'),
         pending('length', 'Длина (мм)'),
         pending('height', 'Высота (мм)'),
         pending('vat_in_price', 'НДС включён в цену'),
         pending('vat_rate', 'Ставка НДС'),
         pending('purchase_price', 'Закупочная цена'),
         pending('ratio', 'Коэф.'),
         optional('barcode', 'Штрихкод')
      );
   return [...basics, { key: 'actions', label: 'Действия' }];
}
