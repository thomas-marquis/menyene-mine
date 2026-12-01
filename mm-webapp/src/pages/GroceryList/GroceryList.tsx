import { useState, useEffect } from 'react'
import { Button } from '../../components/common/Button/Button'
import type { GroceryItem, GroceryItemCreate } from '../../types/grocery.types'
import { Container, Row, Col, Form, Alert, Badge, ListGroup, Spinner } from 'react-bootstrap'
import { useAppDispatch, useAppSelector } from '../../store'
import {
  loadGroceries,
  addGroceryItem,
  updateGroceryItem,
  deleteGroceryItem,
  clearCompletedGroceryItems,
} from '../../store/groceries/thunks'
import { selectGroceryItems } from '../../store/groceries/selectors'

const emptyNewItem: GroceryItemCreate = { name: '', quantity: '', is_completed: false }

export const GroceryListPage = () => {
  const dispatch = useAppDispatch()
  const groceryItems = useAppSelector(selectGroceryItems)
  const isLoading = useAppSelector((state) => state.groceries.isLoading)
  const error = useAppSelector((state) => state.groceries.error)
  const [newItem, setNewItem] = useState<GroceryItemCreate>(emptyNewItem)
  const [successMessage, setSuccessMessage] = useState<string | null>(null)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const [editingItem, setEditingItem] = useState<GroceryItem | null>(null)

  useEffect(() => {
    dispatch(loadGroceries())
  }, [dispatch])

  const showSuccessMessage = (message: string) => {
    setSuccessMessage(message)
    setTimeout(() => {
      setSuccessMessage(null)
    }, 3000)
  }

  const showErrorMessage = (message: string) => {
    setErrorMessage(message)
    setTimeout(() => {
      setErrorMessage(null)
    }, 3000)
  }

  const handleAddItem = async (e: React.SubmitEvent) => {
    e.preventDefault()
    if (!newItem.name.trim()) {
      return
    }

    const result = await dispatch(
      addGroceryItem({
        name: newItem.name.trim(),
        quantity: newItem.quantity?.trim() || null,
        is_completed: false,
      }),
    )
    if (addGroceryItem.fulfilled.match(result)) {
      setNewItem(emptyNewItem)
      showSuccessMessage('Grocery item added successfully!')
    } else {
      showErrorMessage('Failed to add the grocery item. Please try again.')
    }
  }

  const handleDeleteItem = async (item: GroceryItem) => {
    const result = await dispatch(deleteGroceryItem(item.id))
    if (deleteGroceryItem.fulfilled.match(result)) {
      showSuccessMessage('Grocery item deleted successfully!')
    } else {
      showErrorMessage('Failed to delete the grocery item. Please try again.')
    }
  }

  const handleToggleCompletion = async (item: GroceryItem) => {
    const newCompletedStatus = !item.is_completed
    const result = await dispatch(
      updateGroceryItem({
        id: item.id,
        updates: {
          name: item.name,
          quantity: item.quantity || undefined,
          is_completed: newCompletedStatus,
        },
      }),
    )
    if (!updateGroceryItem.fulfilled.match(result)) {
      showErrorMessage('Failed to update the grocery item. Please try again.')
    }
  }

  const handleStartEdit = (item: GroceryItem) => {
    setEditingItem({ ...item })
  }

  const handleCancelEdit = () => {
    setEditingItem(null)
  }

  const handleSaveEdit = async () => {
    if (!editingItem || !editingItem.name.trim()) {
      return
    }

    const result = await dispatch(
      updateGroceryItem({
        id: editingItem.id,
        updates: {
          name: editingItem.name.trim(),
          quantity: editingItem.quantity?.trim() || null,
          is_completed: editingItem.is_completed,
        },
      }),
    )
    if (updateGroceryItem.fulfilled.match(result)) {
      setEditingItem(null)
      showSuccessMessage('Grocery item updated successfully!')
    } else {
      showErrorMessage('Failed to update the grocery item. Please try again.')
    }
  }

  const handleClearCompleted = async () => {
    const completedIds = groceryItems
      .filter((item) => item.is_completed)
      .map((item) => item.id)
    const result = await dispatch(clearCompletedGroceryItems(completedIds))
    if (clearCompletedGroceryItems.fulfilled.match(result)) {
      showSuccessMessage('Completed items cleared successfully!')
    } else {
      showErrorMessage('Failed to clear completed items. Please try again.')
    }
  }

  const completedCount = groceryItems.filter((item) => item.is_completed).length
  const activeCount = groceryItems.length - completedCount

  if (isLoading && groceryItems.length === 0) {
    return (
      <Container className='py-5 text-center'>
        <Spinner animation='border' variant='primary' role='status' className='mb-3'>
          <span className='visually-hidden'>Loading...</span>
        </Spinner>
        <p>Loading grocery list...</p>
      </Container>
    )
  }

  if (error && groceryItems.length === 0) {
    return (
      <Container className='py-5 text-center'>
        <Alert variant='danger' className='mb-4'>
          {error}
        </Alert>
        <Button
          onClick={() => dispatch(loadGroceries())}
          variant='primary'
          disabled={isLoading}
        >
          {isLoading ? 'Loading...' : 'Retry'}
        </Button>
      </Container>
    )
  }

  return (
    <Container className='py-4'>
      {successMessage && (
        <Alert variant='success' className='mb-4'>
          {successMessage}
        </Alert>
      )}
      {errorMessage && (
        <Alert variant='danger' className='mb-4'>
          {errorMessage}
        </Alert>
      )}

      {/* Header */}
      <div className='d-flex flex-column flex-md-row justify-content-between align-items-start align-items-md-center mb-4 gap-3'>
        <h1 className='mb-0' style={{ fontSize: '2rem', fontWeight: 700, color: '#2c3e50' }}>
          Grocery List
        </h1>
        {completedCount > 0 && (
          <Button
            onClick={handleClearCompleted}
            variant='danger'
            size='sm'
            disabled={isLoading}
            className='btn-outline-danger text-white'
            style={{ borderColor: '#dc3545' }}
          >
            <i className='bi bi-trash me-2'></i>
            Clear Completed ({completedCount})
          </Button>
        )}
      </div>

      {/* Stats */}
      <div className='d-flex gap-4 mb-4 flex-wrap'>
        <Badge bg='primary' className='p-2'>
          <span className='fw-bold'>{activeCount}</span> active
        </Badge>
        <Badge bg='success' className='p-2'>
          <span className='fw-bold'>{completedCount}</span> completed
        </Badge>
        <Badge bg='secondary' className='p-2'>
          <span className='fw-bold'>{groceryItems.length}</span> total
        </Badge>
      </div>

      {/* Add Form */}
      <Form onSubmit={handleAddItem} className='mb-4'>
        <div className='d-flex flex-column align-items-center gap-2'>
          <Form.Control
            type='text'
            placeholder='Item name (required)'
            value={newItem.name}
            onChange={(e) => setNewItem({ ...newItem, name: e.target.value })}
            disabled={isLoading}
            required
            className='w-100'
            style={{ maxWidth: '400px' }}
          />
          <Form.Control
            type='text'
            placeholder='Quantity (optional)'
            value={newItem.quantity ?? ''}
            onChange={(e) => setNewItem({ ...newItem, quantity: e.target.value || null })}
            disabled={isLoading}
            className='w-100'
            style={{ maxWidth: '400px' }}
          />
          <Button
            type='submit'
            variant='primary'
            disabled={isLoading || !newItem.name.trim()}
            className='w-100'
            style={{ maxWidth: '400px' }}
          >
            <i className='bi bi-plus-lg me-2'></i>
            Add Item
          </Button>
        </div>
      </Form>

      {/* Grocery List */}
      <Container className='mx-auto' style={{ maxWidth: '800px' }}>
        {groceryItems.length > 0 ? (
          <ListGroup variant='flush'>
            {groceryItems.map((item) => (
              <ListGroup.Item
                key={item.id}
                className={`border-0 border-bottom px-0 py-3 ${item.is_completed ? 'text-muted' : ''}`}
                style={{ backgroundColor: 'transparent' }}
              >
                {editingItem && editingItem.id === item.id ? (
                  <Row className='g-2 align-items-center'>
                    <Col md={4}>
                      <Form.Control
                        type='text'
                        value={editingItem.name}
                        onChange={(e) => setEditingItem({ ...editingItem, name: e.target.value })}
                        disabled={isLoading}
                        autoFocus
                        size='sm'
                      />
                    </Col>
                    <Col md={3}>
                      <Form.Control
                        type='text'
                        placeholder='Quantity (optional)'
                        value={editingItem.quantity ?? ''}
                        onChange={(e) =>
                          setEditingItem({ ...editingItem, quantity: e.target.value || null })
                        }
                        disabled={isLoading}
                        size='sm'
                      />
                    </Col>
                    <Col md={5} className='d-flex gap-2 justify-content-end'>
                      <Button
                        onClick={() => handleSaveEdit()}
                        variant='primary'
                        size='sm'
                        disabled={isLoading || !editingItem.name.trim()}
                      >
                        <i className='bi bi-check-lg'></i>
                      </Button>
                      <Button
                        onClick={handleCancelEdit}
                        variant='secondary'
                        size='sm'
                        disabled={isLoading}
                      >
                        <i className='bi bi-x-lg'></i>
                      </Button>
                    </Col>
                  </Row>
                ) : (
                  <Row className='g-2 align-items-center'>
                    <Col className='d-flex align-items-center gap-2'>
                      <Form.Check
                        type='checkbox'
                        checked={item.is_completed}
                        onChange={() => handleToggleCompletion(item)}
                        disabled={isLoading}
                        id={`item-${item.id}`}
                        className='mt-0'
                      />
                      <div>
                        <span
                          className={`fw-medium ${item.is_completed ? 'text-decoration-line-through' : ''}`}
                        >
                          {item.name}
                        </span>
                        {item.quantity && (
                          <span
                            className={`text-muted ms-2 ${item.is_completed ? 'text-decoration-line-through' : ''}`}
                          >
                            - {item.quantity}
                          </span>
                        )}
                      </div>
                    </Col>
                    <Col className='d-flex gap-2 justify-content-end'>
                      <Button
                        onClick={() => handleStartEdit(item)}
                        variant='outline'
                        size='sm'
                        disabled={isLoading}
                        className='px-2 py-1'
                      >
                        <i className='bi bi-pencil'></i>
                      </Button>
                      <Button
                        onClick={() => handleDeleteItem(item)}
                        variant='danger'
                        size='sm'
                        disabled={isLoading}
                        className='px-2 py-1 btn-outline-danger text-white'
                        style={{ borderColor: '#dc3545' }}
                      >
                        <i className='bi bi-trash'></i>
                      </Button>
                    </Col>
                  </Row>
                )}
              </ListGroup.Item>
            ))}
          </ListGroup>
        ) : (
          <Container className='py-5 text-center'>
            <div className='mb-4'>
              <i className='bi bi-cart text-muted' style={{ fontSize: '4rem' }}></i>
            </div>
            <h3 className='mb-2'>Your grocery list is empty</h3>
            <p className='text-muted mb-4'>Start by adding items to your grocery list!</p>
          </Container>
        )}
      </Container>
    </Container>
  )
}
