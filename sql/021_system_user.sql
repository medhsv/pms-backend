INSERT INTO users (id, email, first_name, role, is_active)
VALUES ('00000000-0000-0000-0000-000000000001', 'system@pms.internal', 'System', 'SUPER_ADMIN', false)
ON CONFLICT (id) DO NOTHING;

-- Sentinel account used only to attribute nightly batch AI costs that serve
-- every user rather than one specific user (Phase 4 scope item 2's
-- asset-news/insight job — see app/modules/intelligence/insights.py). Goal
-- assessments stay attributed to the real owning user; only this one
-- shared-table batch feature uses the sentinel. is_active=false so it can
-- never authenticate even if a login path were misused.
