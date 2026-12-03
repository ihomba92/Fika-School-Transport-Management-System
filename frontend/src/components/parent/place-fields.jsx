import { useEffect, useRef, useState } from 'react'
import { Controller, useWatch } from 'react-hook-form'
import { FormField } from '@/components/auth/form-field'
import { TextInput } from '@/components/auth/text-input'
import { LocationPicker } from '@/components/map/location-picker'
import { useTranslation } from 'react-i18next'
import { getAddressAt } from '@/services/places-service'

// Wait this long after the pin stops moving before asking for the street,
// so dragging the pin across the map asks once, not at every step.
const LOOKUP_DELAY_MS = 500

// When the pin is placed (a tap, a drag or "Use my location"), fills in
// "Street, estate or building" from the map. Never replaces what the parent
// typed: only an empty field, or one still holding the last filled-in text.
function useAddressFromPin({ name, setValue, getValues }) {
  const [status, setStatus] = useState('idle') // idle | finding | filled
  const filled = useRef(null)
  const timer = useRef(null)
  const latest = useRef(0)

  useEffect(() => () => clearTimeout(timer.current), [])

  function pinMoved(position) {
    clearTimeout(timer.current)
    if (!position || !setValue) return
    const ask = ++latest.current
    timer.current = setTimeout(async () => {
      const current = (getValues(`${name}.address`) ?? '').trim()
      if (current && current !== filled.current) return
      setStatus('finding')
      let address = null
      try {
        address = await getAddressAt(position)
      } catch {
        // No street name is fine; the parent types it.
      }
      if (ask !== latest.current) return // the pin moved again meanwhile
      const now = (getValues(`${name}.address`) ?? '').trim()
      if (address && (!now || now === filled.current)) {
        filled.current = address
        setValue(`${name}.address`, address, {
          shouldValidate: true,
          shouldDirty: true,
        })
        setStatus('filled')
      } else {
        setStatus('idle')
      }
    }, LOOKUP_DELAY_MS)
  }

  return { status, filled, pinMoved }
}

// The address, map pin and directions for a pickup or drop-off point.
// `name` is 'pickup' or 'dropoff'; the fields are stored under it.
export function PlaceFields({
  name,
  label,
  register,
  control,
  setValue,
  getValues,
  errors,
}) {
  const { t } = useTranslation()
  const { status, filled, pinMoved } = useAddressFromPin({
    name,
    setValue,
    getValues,
  })
  const address = useWatch({ control, name: `${name}.address` })
  const fromMap = status === 'filled' && address === filled.current
  const hint =
    status === 'finding'
      ? t('Finding the street from the map…')
      : fromMap
        ? t('Filled in from the map. Check it, and change it if the driver knows it by another name.')
        : t('The driver sees this, so name something they can find.')
  const placeErrors = errors[name] ?? {}
  const pinErrorId = `${name}-position-error`

  return (
    <div className="flex flex-col gap-4">
      <FormField
        id={`${name}-address`}
        label={t('Street, estate or building')}
        hint={hint}
        error={placeErrors.address?.message}
      >
        {(field) => (
          <TextInput
            autoComplete="street-address"
            placeholder={t('e.g. Argwings Kodhek Rd, Kilimani')}
            {...field}
            {...register(`${name}.address`)}
          />
        )}
      </FormField>

      <div className="flex flex-col gap-2">
        <span className="text-sm font-semibold" id={`${name}-map-label`}>
          {t('{{place}} on the map', { place: label })}
        </span>
        <Controller
          name={`${name}.position`}
          control={control}
          render={({ field }) => (
            <div
              role="group"
              aria-labelledby={`${name}-map-label`}
              aria-describedby={placeErrors.position ? pinErrorId : undefined}
              className="overflow-hidden rounded-2xl border"
            >
              <LocationPicker
                value={field.value}
                onChange={(position) => {
                  field.onChange(position)
                  pinMoved(position)
                }}
                label={label}
                className="h-64"
              />
            </div>
          )}
        />
        {placeErrors.position && (
          <p id={pinErrorId} className="text-sm font-medium text-danger">
            {t(placeErrors.position.message)}
          </p>
        )}
      </div>

      <FormField
        id={`${name}-landmark`}
        label={t('Landmark or directions for the driver (optional)')}
        error={placeErrors.landmark?.message}
      >
        {(field) => (
          <TextInput
            placeholder={t('e.g. Green gate next to Yaya Centre parking exit')}
            {...field}
            {...register(`${name}.landmark`)}
          />
        )}
      </FormField>
    </div>
  )
}
