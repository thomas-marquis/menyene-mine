import type { GroceryItem } from '../../types'

export interface GroceriesState {
  items: GroceryItem[]
  isLoading: boolean
  error: string
}
