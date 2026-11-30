import { createSlice, type SerializedError } from '@reduxjs/toolkit'
import type { GroceriesState } from './state'
import {
  loadGroceries,
  addGroceryItem,
  updateGroceryItem,
  deleteGroceryItem,
  clearCompletedGroceryItems,
} from './thunks'

const initialState: GroceriesState = {
  items: [],
  error: '',
  isLoading: false,
}

const handlePending = (state: GroceriesState) => {
  state.isLoading = true
  state.error = ''
}

const handleRejected = (state: GroceriesState, action: { error: SerializedError }) => {
  state.isLoading = false
  state.error = action.error.message ?? 'An error occurred'
}

const groceriesSlice = createSlice({
  name: 'groceries',
  initialState,
  reducers: {},
  extraReducers: (builder) => {
    builder
      .addCase(loadGroceries.pending, handlePending)
      .addCase(loadGroceries.fulfilled, (state, action) => {
        state.items = action.payload
        state.isLoading = false
      })
      .addCase(loadGroceries.rejected, handleRejected)
      .addCase(addGroceryItem.pending, handlePending)
      .addCase(addGroceryItem.fulfilled, (state, action) => {
        state.items.push(action.payload)
        state.isLoading = false
      })
      .addCase(addGroceryItem.rejected, handleRejected)
      .addCase(updateGroceryItem.pending, handlePending)
      .addCase(updateGroceryItem.fulfilled, (state, action) => {
        state.items = state.items.map((item) =>
          item.id === action.payload.item.id ? action.payload.item : item,
        )
        state.isLoading = false
      })
      .addCase(updateGroceryItem.rejected, handleRejected)
      .addCase(deleteGroceryItem.pending, handlePending)
      .addCase(deleteGroceryItem.fulfilled, (state, action) => {
        state.items = state.items.filter((item) => item.id !== action.payload.id)
        state.isLoading = false
      })
      .addCase(deleteGroceryItem.rejected, handleRejected)
      .addCase(clearCompletedGroceryItems.pending, handlePending)
      .addCase(clearCompletedGroceryItems.fulfilled, (state, action) => {
        state.items = state.items.filter((item) => !action.payload.includes(item.id))
        state.isLoading = false
      })
      .addCase(clearCompletedGroceryItems.rejected, handleRejected)
  },
})

export default groceriesSlice.reducer
