import { useState, useCallback } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { Button } from '../../components/common/Button/Button'
import { recipeDraftService } from '../../services/recipeDraftService'
import { Container, Form, Alert, Card, ListGroup } from 'react-bootstrap'

export const RecipeGeneratorPage = () => {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const [instruction, setInstruction] = useState(searchParams.get('instruction') || '')
  const [includeMealContext, setIncludeMealContext] = useState(true)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const handleInstructionChange = (e: React.ChangeEvent<HTMLTextAreaElement>) => {
    setInstruction(e.target.value)
    setError(null)
  }

  const handleGenerate = useCallback(
    async (e: React.SubmitEvent) => {
      e.preventDefault()

      const trimmedInstruction = instruction.trim()
      if (!trimmedInstruction) {
        setError('Please enter an instruction to generate a recipe')
        return
      }

      try {
        setIsSubmitting(true)
        setError(null)

        const draft = await recipeDraftService.generateDraft({
          instruction: trimmedInstruction,
          max_drafts: 1,
          include_meal_context: includeMealContext,
        })

        navigate(`/recipes/drafts/${draft.id}`)
      } catch (err: any) {
        console.error('Error starting generation:', err)
        let errorMessage = 'Failed to start generation. Please try again.'
        if (err.response?.data?.detail) {
          errorMessage = err.response.data.detail
        } else if (err.request) {
          errorMessage = 'Network error. Please check your connection and that the backend is running.'
        } else if (err.message) {
          errorMessage = err.message
        }
        setError(errorMessage)
        setIsSubmitting(false)
      }
    },
    [instruction, includeMealContext, navigate],
  )

  const handleViewAllDrafts = () => {
    navigate('/recipes/drafts')
  }

  const handleGoBack = () => {
    navigate('/')
  }

  const examplePrompts = [
    'Create a quick and easy pasta recipe for weeknight dinner',
    'Generate a healthy vegetarian salad recipe',
    'Make a traditional Italian lasagna recipe',
    'Create a spicy Thai curry recipe',
    'Generate a dessert recipe using chocolate and berries',
    'Create a gluten-free breakfast recipe',
    'Make a low-carb dinner recipe',
    'Generate a recipe for a summer barbecue',
  ]

  const handleUseExample = (example: string) => {
    setInstruction(example)
    setError(null)
  }

  return (
    <Container className='py-4'>
      <div className='d-flex align-items-center mb-4'>
        <Button
          onClick={handleGoBack}
          variant='outline'
          size='md'
          disabled={isSubmitting}
          className='me-3'
        >
          <i className='bi bi-arrow-left me-2'></i>
          Back to Recipes
        </Button>

        <div>
          <h1
            className='mb-1 d-flex align-items-center gap-2'
            style={{ fontSize: '2rem', fontWeight: 700, color: '#2c3e50' }}
          >
            <i className='bi bi-robot'></i>
            AI Recipe Generator
          </h1>
          <p className='text-muted mb-0'>
            Describe what you want to cook, and our AI will generate recipe ideas for you!
          </p>
        </div>
      </div>

      {error && (
        <Alert variant='danger' className='mb-4'>
          <strong>Error:</strong> {error}
        </Alert>
      )}

      <Card className='mb-4'>
        <Card.Body>
          <Form onSubmit={handleGenerate}>
            <Form.Group className='mb-3'>
              <Form.Label htmlFor='instruction' className='fw-semibold'>
                Describe your recipe idea:
              </Form.Label>
              <Form.Control
                as='textarea'
                id='instruction'
                rows={6}
                value={instruction}
                onChange={handleInstructionChange}
                placeholder='e.g., Create a quick vegetarian pasta dish with tomatoes and basil...'
                disabled={isSubmitting}
              />
              <Form.Text className='text-muted'>
                Be as specific as you like! The AI will generate recipes based on your description.
              </Form.Text>
            </Form.Group>

            <Form.Group className='mb-3'>
              <Form.Check
                type='checkbox'
                id='include-meal-context'
                label='Use recent meals as context (helps the AI suggest different dishes)'
                checked={includeMealContext}
                onChange={(e) => setIncludeMealContext(e.target.checked)}
                disabled={isSubmitting}
              />
            </Form.Group>

            <div className='d-flex flex-wrap gap-2'>
              <Button
                type='submit'
                variant='primary'
                size='lg'
                disabled={isSubmitting || !instruction.trim()}
              >
                <i className='bi bi-magic me-2'></i>
                {isSubmitting ? 'Starting...' : 'Generate Recipe'}
              </Button>

              <Button
                type='button'
                variant='outline'
                size='lg'
                onClick={handleViewAllDrafts}
                disabled={isSubmitting}
              >
                <i className='bi bi-folder me-2'></i>
                View All Drafts
              </Button>
            </div>
          </Form>
        </Card.Body>
      </Card>

      <Card className='mb-4'>
        <Card.Body>
          <h3
            className='mb-3 d-flex align-items-center gap-2'
            style={{ fontSize: '1.25rem', fontWeight: 600, color: '#2c3e50' }}
          >
            <i className='bi bi-lightbulb'></i>
            Need inspiration? Try these examples:
          </h3>
          <ListGroup variant='flush'>
            {examplePrompts.map((example, index) => (
              <ListGroup.Item
                key={index}
                className='border-0 px-0 py-2'
                style={{ backgroundColor: 'transparent', cursor: 'pointer' }}
                onClick={() => handleUseExample(example)}
                disabled={isSubmitting}
                action
              >
                <div className='d-flex align-items-center gap-2 text-primary'>
                  <i className='bi bi-arrow-right-circle'></i>
                  <span>{example}</span>
                </div>
              </ListGroup.Item>
            ))}
          </ListGroup>
        </Card.Body>
      </Card>

    </Container>
  )
}
