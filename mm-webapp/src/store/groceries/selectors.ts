import type { RootState } from '..'

export const selectGroceryItems = (state: RootState) => state.groceries.items

export const selectGroceryItemById = (id: number) => (state: RootState) =>
  state.groceries.items.find((item) => item.id === id)
