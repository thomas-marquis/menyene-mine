import { createSlice, type PayloadAction } from '@reduxjs/toolkit'
import type { RootState } from '../index'
import type { StatsResponse } from '../../types/stats.types'
import type { StatsState } from './state'
import { getAllStats } from './thunks'
import { addGroceryItem, deleteGroceryItem, updateGroceryItem } from '../groceries/thunks'

const initialState: StatsState = {
  recipes: 0,
  pendingDrafts: 0,
  uncheckedGroceries: 0,
}

// Helper function to format count for display
const formatCount = (count: number): string => {
  return count > 99 ? '99+' : count.toString()
}

// Helper function to extract counts from stats response
export const extractCountsFromStats = (stats: StatsResponse) => ({
  recipes: stats.recipes.total_count,
  pendingDrafts: stats.drafts.draft_count,
  uncheckedGroceries: stats.groceries.active_count,
})

const statsSlice = createSlice({
  name: 'stats',
  initialState,
  reducers: {
    // Increment recipe count
    incrementRecipeCount: (state) => {
      state.recipes += 1
    },

    // Decrement recipe count
    decrementRecipeCount: (state) => {
      state.recipes = Math.max(0, state.recipes - 1)
    },

    // Increment pending draft count
    incrementPendingDraftCount: (state) => {
      state.pendingDrafts += 1
    },

    // Decrement pending draft count
    decrementPendingDraftCount: (state) => {
      state.pendingDrafts = Math.max(0, state.pendingDrafts - 1)
    },

    // Set pending draft count (for when drafts are validated/rejected)
    setPendingDraftCount: (state, action: PayloadAction<number>) => {
      state.pendingDrafts = Math.max(0, action.payload)
    },

    // Increment unchecked grocery count
    incrementUncheckedGroceryCount: (state) => {
      state.uncheckedGroceries += 1
    },

    // Decrement unchecked grocery count
    decrementUncheckedGroceryCount: (state) => {
      state.uncheckedGroceries = Math.max(0, state.uncheckedGroceries - 1)
    },

    // Set unchecked grocery count
    setUncheckedGroceryCount: (state, action: PayloadAction<number>) => {
      state.uncheckedGroceries = Math.max(0, action.payload)
    },

    // Reset stats
    resetStats: () => initialState,
  },
  extraReducers: (builder) => {
    builder
      .addCase(getAllStats.fulfilled, (state, action) => {
        const counts = extractCountsFromStats(action.payload)
        state.recipes = counts.recipes
        state.pendingDrafts = counts.pendingDrafts
        state.uncheckedGroceries = counts.uncheckedGroceries
      })
      .addCase(addGroceryItem.fulfilled, (state, action) => {
        if (!action.payload.is_completed) {
          state.uncheckedGroceries += 1
        }
      })
      .addCase(updateGroceryItem.fulfilled, (state, action) => {
        const { item, wasCompleted } = action.payload
        if (wasCompleted && !item.is_completed) {
          state.uncheckedGroceries += 1
        } else if (!wasCompleted && item.is_completed) {
          state.uncheckedGroceries = Math.max(0, state.uncheckedGroceries - 1)
        }
      })
      .addCase(deleteGroceryItem.fulfilled, (state, action) => {
        if (!action.payload.wasCompleted) {
          state.uncheckedGroceries = Math.max(0, state.uncheckedGroceries - 1)
        }
      })
  },
})

// Export actions
export const {
  incrementRecipeCount,
  decrementRecipeCount,
  incrementPendingDraftCount,
  decrementPendingDraftCount,
  setPendingDraftCount,
  incrementUncheckedGroceryCount,
  decrementUncheckedGroceryCount,
  setUncheckedGroceryCount,
  resetStats,
} = statsSlice.actions

// Export helper function for display
export const getFormattedCount = (
  state: RootState,
  statType: 'recipes' | 'pendingDrafts' | 'uncheckedGroceries',
) => {
  const count = state.stats[statType]
  return count > 0 ? formatCount(count) : null
}

export default statsSlice.reducer
