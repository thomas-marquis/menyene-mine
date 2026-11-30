import type { RootState } from '..'

export const selectGroceryItems = (state: RootState) => state.groceries.items
