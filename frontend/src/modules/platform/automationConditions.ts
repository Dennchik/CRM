import type { AutomationLink, ProcessDefinition } from './automationDesigner';

export type AutomationCondition =
   | { kind: 'title_contains'; value: string }
   | { kind: 'has_link'; value: AutomationLink }
   | ConditionGroup;
export interface ConditionGroup {
   kind: 'group';
   operator: 'and' | 'or';
   items: AutomationCondition[];
}
export const cloneConditions = (
   value: ConditionGroup | null
): ConditionGroup | null =>
   value
      ? {
           ...value,
           items: value.items.map((item) =>
              item.kind === 'group' ? cloneConditions(item)! : { ...item }
           ),
        }
      : null;

export function processConditions(
   value: ProcessDefinition
): ConditionGroup | null {
   if (value.schema_version === 2) return value.conditions ?? null;
   const items: AutomationCondition[] = [];
   if (value.title_contains)
      items.push({ kind: 'title_contains', value: value.title_contains });
   if (value.required_link !== 'any')
      items.push({ kind: 'has_link', value: value.required_link });
   return items.length ? { kind: 'group', operator: 'and', items } : null;
}
export function conditionStats(root: ConditionGroup | null) {
   let nodes = 0,
      leaves = 0,
      depth = 0;
   function walk(value: AutomationCondition, level: number) {
      nodes++;
      if (value.kind === 'group') {
         depth = Math.max(depth, level);
         value.items.forEach((item) => walk(item, level + 1));
      } else leaves++;
   }
   if (root) walk(root, 1);
   return { nodes, leaves, depth };
}
export function conditionProblem(root: ConditionGroup | null): string {
   const stats = conditionStats(root);
   if (stats.depth > 3 || stats.leaves > 12 || stats.nodes > 24)
      return 'Допустимы три уровня групп, 12 условий и 24 элемента.';
   function problem(value: AutomationCondition): string {
      if (value.kind === 'group')
         return !value.items.length
            ? 'Добавьте условие в пустую группу или удалите её.'
            : (value.items.map(problem).find(Boolean) ?? '');
      return value.kind === 'title_contains' && !value.value.trim()
         ? 'Введите фрагмент названия задачи.'
         : '';
   }
   return root ? problem(root) : '';
}
