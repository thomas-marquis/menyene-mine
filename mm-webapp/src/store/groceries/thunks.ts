import { createAsyncThunk } from '@reduxjs/toolkit'
import { groceryService } from '../../services'
import type { GroceryItem, GroceryItemCreate, GroceryItemUpdate } from '../../types'
import type { RootState } from '../index'
import { selectGroceryItemById } from './selectors'

export const loadGroceries = createAsyncThunk('groceries/load', async () => {
  const response = await groceryService.getAllGroceryItems()
  return response.grocery_items
})

export const addGroceryItem = createAsyncThunk(
  'groceries/addItem',
  async (item: GroceryItemCreate) => {
    const newItem = await groceryService.createGroceryItem(item)
    return newItem
  },
)

export const updateGroceryItem = createAsyncThunk<
  { item: GroceryItem; wasCompleted: boolean },
  { id: number; updates: GroceryItemUpdate },
  { state: RootState }
>('groceries/updateItem', async ({ id, updates }, { getState }) => {
  const wasCompleted = selectGroceryItemById(id)(getState())?.is_completed ?? false
  const item = await groceryService.updateGroceryItem(id, updates)
  return { item, wasCompleted }
})

export const deleteGroceryItem = createAsyncThunk<
  { id: number; wasCompleted: boolean },
  number,
  { state: RootState }
>('groceries/deleteItem', async (id, { getState }) => {
  const wasCompleted = selectGroceryItemById(id)(getState())?.is_completed ?? false
  await groceryService.deleteGroceryItem(id)
  return { id, wasCompleted }
})

export const clearCompletedGroceryItems = createAsyncThunk(
  'groceries/clearCompleted',
  async (ids: number[]) => {
    await Promise.all(ids.map((id) => groceryService.deleteGroceryItem(id)))
    return ids
  },
)
