import { listAnalyses, createAnalysis, deleteAnalysis as apiDeleteAnalysis } from './api'

export async function loadAnalyses(q) {
  return await listAnalyses(q)
}

export async function addAnalysis(analysis) {
  return await createAnalysis(analysis)
}

export async function removeAnalysis(id) {
  return await apiDeleteAnalysis(id)
}
