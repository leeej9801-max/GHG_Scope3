import { createContext, useContext } from 'react'

export const ProcessorContext = createContext({ user: '', setName: () => {} })

export const useProcessor = () => useContext(ProcessorContext)
