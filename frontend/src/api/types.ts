export interface UserDetail {
  id: string;
  email: string;
  full_name: string;
  roles: string[];
  is_active: boolean;
  permissions: string[];
  created_at: string;
  last_login_at: string | null;
}

export interface TokenPair {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
  user: UserDetail;
}

export interface Competency {
  id: string;
  code: string;
  name: string;
  description: string;
  domain: string;
}

export interface Block {
  id: string;
  kind: string;
  title: string;
  body: string;
  code: string | null;
  position: number;
  meta: Record<string, unknown>;
}

export interface LessonSummary {
  id: string;
  module_id: string;
  slug: string;
  title: string;
  topic: string;
  objective: string;
  estimated_minutes: number;
  position: number;
  is_published: boolean;
  competencies: Competency[];
}

export interface LessonDetail extends LessonSummary {
  blocks: Block[];
  module_slug: string;
  module_title: string;
  programme_slug: string;
  programme_title: string;
}

export interface ModuleSummary {
  id: string;
  programme_id: string;
  slug: string;
  title: string;
  description: string;
  position: number;
  is_published: boolean;
  lessons: LessonSummary[];
}

export interface ProgrammeSummary {
  id: string;
  slug: string;
  title: string;
  tagline: string;
  description: string;
  level: string;
  duration_weeks: number;
  version: number;
  is_published: boolean;
  module_count: number;
  lesson_count: number;
}

export interface ProgrammeDetail extends ProgrammeSummary {
  modules: ModuleSummary[];
}

export interface EnrollmentOut {
  id: string;
  programme_id: string;
  programme_title: string;
  status: string;
  enrolled_at: string;
  completed_at: string | null;
  lessons_total: number;
  lessons_completed: number;
  progress_percent: number;
}

export interface CompetencyProgress {
  code: string;
  name: string;
  domain: string;
  score: number;
  level: number;
  evidence_count: number;
}

export interface DashboardSummary {
  enrollments: EnrollmentOut[];
  lessons_completed: number;
  lessons_total: number;
  progress_percent: number;
  latest_quiz_score: number | null;
  streak_days: number;
  competencies: CompetencyProgress[];
}

export interface QuizSummary {
  id: string;
  slug: string;
  title: string;
  description: string;
  kind: string;
  lesson_id: string | null;
  programme_id: string | null;
  passing_percentage: number;
  max_attempts: number;
  question_count: number;
}

export interface QuestionPublic {
  id: string;
  kind: string;
  prompt: string;
  options: string[];
  points: number;
  position: number;
}

export interface QuizDetail extends QuizSummary {
  questions: QuestionPublic[];
}

export interface AttemptAnswerOut {
  question_id: string;
  kind: string;
  prompt: string;
  options: string[];
  response: Record<string, unknown>;
  is_correct: boolean | null;
  awarded_points: number;
  max_points: number;
  feedback: string;
  graded_by: string | null;
  correct_index: number | null;
  explanation: string | null;
  needs_review: boolean;
  ai_proposed_points: number | null;
  ai_feedback: string;
}

export interface AttemptOut {
  id: string;
  quiz_id: string;
  quiz_title: string;
  status: string;
  started_at: string;
  submitted_at: string | null;
  graded_at: string | null;
  score: number;
  max_score: number;
  percentage: number;
  passed: boolean;
  answers: AttemptAnswerOut[];
  pending_review: number;
}

export interface AttemptStartResponse {
  attempt_id: string;
  quiz: QuizDetail;
  started_at: string;
  expires_at: string | null;
  attempts_used: number;
  attempts_remaining: number;
}

export interface ConversationOut {
  id: string;
  title: string;
  lesson_id: string | null;
  mode: string;
  is_archived: boolean;
  created_at: string;
  updated_at: string;
  message_count: number;
}

export interface MessageOut {
  id: string;
  role: string;
  content: string;
  model: string | null;
  created_at: string;
  latency_ms: number;
}

export interface ConversationDetail extends ConversationOut {
  messages: MessageOut[];
}

export interface ChatResponse {
  conversation_id: string;
  message: MessageOut;
  usage: {
    provider: string;
    model: string;
    prompt_tokens: number;
    completion_tokens: number;
    total_tokens: number;
    cost_usd: number;
    latency_ms: number;
  };
}

export interface TutorInfo {
  provider: string;
  model: string;
  online: boolean;
  monthly_budget_usd: number;
  monthly_spend_usd: number;
  requests_remaining_this_hour: number;
}

export interface CodeRunOut {
  id: string;
  language: string;
  status: string;
  stdout: string;
  stderr: string;
  exit_code: number | null;
  duration_ms: number;
  timed_out: boolean;
  ai_review: string | null;
  created_at: string;
}

export interface DatasetColumn {
  name: string;
  dtype: string;
  non_null: number;
  null_count: number;
  unique_count: number;
  sample: unknown[];
}

export interface DatasetOut {
  id: string;
  slug: string;
  name: string;
  description: string;
  format: string;
  file_name: string;
  size_bytes: number;
  row_count: number;
  column_count: number;
  columns: DatasetColumn[];
  is_public: boolean;
  tags: string[];
  version: number;
  created_at: string;
  updated_at: string;
}

export interface DatasetPreview {
  dataset_id: string;
  columns: string[];
  rows: Record<string, unknown>[];
  total_rows: number;
  offset: number;
  limit: number;
}

export interface ProjectOut {
  id: string;
  slug: string;
  programme_id: string;
  module_id: string | null;
  title: string;
  description: string;
  brief: string;
  checklist: string[];
  position: number;
  is_published: boolean;
  required_for_completion: boolean;
}

export interface SubmissionOut {
  id: string;
  project_id: string;
  user_id: string;
  title: string;
  content: string;
  dataset_id: string | null;
  status: string;
  submitted_at: string | null;
  score: number;
  max_score: number;
  feedback: string;
  reviewed_by_id: string | null;
  reviewed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface NoteOut {
  id: string;
  lesson_id: string | null;
  title: string;
  content: string;
  created_at: string;
  updated_at: string;
}

export interface AuditLogOut {
  id: string;
  actor_user_id: string | null;
  action: string;
  resource_type: string;
  resource_id: string;
  created_at: string;
}

export interface UsageSummary {
  month: string;
  requests: number;
  failed_requests: number;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  cost_usd: number;
  budget_usd: number;
  budget_remaining_usd: number;
  by_purpose: { purpose: string; requests: number; cost_usd: number }[];
}

