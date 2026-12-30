export interface DataTableColumn {
   /** Стабильный ключ столбца. Используется в слотах и настройках. */
   key: string;
   /** Название столбца в таблице и окне настройки. */
   label: string;
   /** Столбец виден при первом открытии списка. */
   defaultVisible?: boolean;
   /** Закреплённый столбец нельзя скрыть или переместить. */
   locked?: boolean;
   /** Разрешает сортировку нажатием на заголовок. */
   sortable?: boolean;
   /** Дополнительные классы заголовка. */
   headerClass?: string;
   /** Дополнительные классы ячеек. */
   cellClass?: string;
}

export interface DataTableColumnPreference {
   key: string;
   visible: boolean;
   order: number;
}
