import { Navigate, Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import ProtectedRoute from "./components/ProtectedRoute";
import Admin from "./pages/Admin";
import Assessments from "./pages/Assessments";
import Curriculum from "./pages/Curriculum";
import Datasets from "./pages/Datasets";
import LessonRoom from "./pages/LessonRoom";
import Login from "./pages/Login";
import Notebook from "./pages/Notebook";
import Overview from "./pages/Overview";
import Projects from "./pages/Projects";

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route
        element={
          <ProtectedRoute>
            <Layout />
          </ProtectedRoute>
        }
      >
        <Route path="/" element={<Overview />} />
        <Route path="/curriculum" element={<Curriculum />} />
        <Route path="/lessons/:lessonId" element={<LessonRoom />} />
        <Route path="/assessment" element={<Assessments />} />
        <Route path="/projects" element={<Projects />} />
        <Route path="/datasets" element={<Datasets />} />
        <Route path="/notebook" element={<Notebook />} />
        <Route path="/admin" element={<Admin />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
