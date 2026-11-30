import { Category } from '../types'

const categories: Category[] = ['All', 'Game Outcome', 'Passing Yards', 'Rushing Yards', 'Receiving Yards', 'Passing TDs', 'TDs']

interface CategoryFiltersProps {
  showLegacyTDs?: boolean
  selected: Category
  onChange: (category: Category) => void
}

function CategoryFilters({ selected, onChange, showLegacyTDs = false }: CategoryFiltersProps) {
  return (
    <div className="category-filters" aria-label="Prop categories">
      {categories.filter(category => category !== 'TDs' || showLegacyTDs || selected === 'TDs').map((category) => (
        <button
          className={`filter-button${selected === category ? ' selected' : ''}`}
          type="button"
          aria-pressed={selected === category}
          onClick={() => onChange(category)}
          key={category}
        >
          {category}
        </button>
      ))}
    </div>
  )
}

export default CategoryFilters
