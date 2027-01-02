-- =====================================================================
-- AAU Campus Q&A Forum with Reputation
-- Pilot Seed Data (School of Information Science)
-- =====================================================================

-- 1. Pilot Department (School of Information Science)
INSERT INTO department (department_code, department_name, is_active)
VALUES ('IS', 'School of Information Science', TRUE)
ON CONFLICT (department_code) DO NOTHING;

-- 2. Starter Courses for School of Information Science
INSERT INTO course (course_code, course_name, department_id)
SELECT v.code, v.name, d.department_id
FROM department d
CROSS JOIN (VALUES
    ('INFS1011', 'Introduction to Information Science'),
    ('INFS2011', 'Fundamentals of Programming I'),
    ('INFS2012', 'Data Structures and Algorithms'),
    ('INFS2021', 'Fundamentals of Database Systems'),
    ('INFS3011', 'Systems Analysis and Design'),
    ('INFS3021', 'Computer Networking and Security'),
    ('INFS3031', 'Web Programming and Design'),
    ('INFS4011', 'Information Retrieval Systems')
) AS v(code, name)
WHERE d.department_code = 'IS'
ON CONFLICT (course_code) DO NOTHING;

-- 3. Core Procedure & Academic Topic Tags
INSERT INTO tag (tag_name)
VALUES
    ('Registration'),
    ('AddDrop'),
    ('Prerequisites'),
    ('Exams'),
    ('Clearance'),
    ('Graduation'),
    ('LabManual'),
    ('Grading'),
    ('Portal'),
    ('Scholarship'),
    ('Other')
ON CONFLICT (tag_name) DO NOTHING;
