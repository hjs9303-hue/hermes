import pathlib
import json

import yaml

class ChangeImpactAnalyzer:
    def __init__(self):
        self.home = pathlib.Path.home()
        self.hermes_root = self.home / ".hermes"
        self.services_path = self.home / ".hermes/registry/services/services.yaml"
        self.jobs_path = self.home / ".hermes/resources/cron/jobs.json"
        self.env_gov_dir = self.home / ".hermes/governance/env"

    def get_service_map(self):
        if not self.services_path.exists():
            return {}
        data = yaml.safe_load(self.services_path.read_text(encoding='utf-8')) or {}
        services = data.get('services') or {}
        return services if isinstance(services, dict) else {}

    def _service_owns_path(self, service_info, target_path):
        files = service_info.get('source_files') or []
        if isinstance(files, str):
            files = [files]
        for source_file in files:
            if not isinstance(source_file, str) or not source_file.strip():
                continue
            if target_path == (self.hermes_root / source_file).resolve():
                return True

        roots = service_info.get('source_roots') or []
        if isinstance(roots, str):
            roots = [roots]
        for root in roots:
            if not isinstance(root, str) or not root.strip():
                continue
            source_root = (self.hermes_root / root).resolve()
            try:
                target_path.relative_to(source_root)
                return True
            except ValueError:
                continue
        return False

    @staticmethod
    def _service_profiles(service_info):
        profiles = service_info.get('profiles')
        if isinstance(profiles, list):
            return [profile for profile in profiles if isinstance(profile, str) and profile]
        profile = service_info.get('profile')
        return [profile] if isinstance(profile, str) and profile else []

    def get_cron_jobs(self):
        if not self.jobs_path.exists(): return []
        with open(self.jobs_path, 'r', encoding='utf-8') as f:
            return json.load(f).get('jobs', [])

    def analyze_file_impact(self, target_path):
        target_path = pathlib.Path(target_path).resolve()
        impacts = {
            "direct_targets": [str(target_path)],
            "affected_services": [],
            "affected_profiles": [],
            "affected_jobs": [],
            "risk_level": "L0",
            "summary": ""
        }

        # 1. Environment Impact
        if "governance/env" in str(target_path):
            impacts["risk_level"] = "L3"
            impacts["summary"] = "Canonical Environment change. Affects almost all runtime processes."
            services = self.get_service_map()
            impacts["affected_services"] = list(services.keys())
            impacts["affected_jobs"] = [j.get('name') for j in self.get_cron_jobs()]
            return impacts

        # 2. Service Map Impact
        if "services.yaml" in str(target_path):
            impacts["risk_level"] = "L3"
            impacts["summary"] = "Execution map change. May lead to process drift or startup failure."
            services = self.get_service_map()
            impacts["affected_services"] = list(services.keys())
            return impacts

        # 3. Script/Code Impact
        file_name = target_path.name
        services = self.get_service_map()
        for s_name, s_info in services.items():
            if not isinstance(s_info, dict):
                continue
            has_declared_sources = bool(s_info.get('source_files') or s_info.get('source_roots'))
            legacy_name_match = not has_declared_sources and file_name in str(s_info)
            if self._service_owns_path(s_info, target_path) or legacy_name_match:
                impacts["affected_services"].append(s_name)
                impacts["affected_profiles"].extend(self._service_profiles(s_info))

        impacts["affected_profiles"] = list(dict.fromkeys(impacts["affected_profiles"]))

        jobs = self.get_cron_jobs()
        for job in jobs:
            # ``script`` is optional for non-executable/health metadata jobs.
            # Treat null or non-string values as having no script dependency;
            # one incomplete registry entry must not abort the whole analysis.
            script = job.get('script')
            if not isinstance(script, str):
                continue
            if file_name in script:
                impacts["affected_jobs"].append(job.get('name'))

        if impacts["affected_services"] or impacts["affected_jobs"]:
            impacts["risk_level"] = "L2" if impacts["risk_level"] == "L0" else impacts["risk_level"]
            impacts["summary"] = f"Detected impact on {len(impacts['affected_services'])} services and {len(impacts['affected_jobs'])} jobs."

        return impacts

if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python execution_impact.py <file_path>")
        sys.exit(1)

    analyzer = ChangeImpactAnalyzer()
    result = analyzer.analyze_file_impact(sys.argv[1])
    print(json.dumps(result, indent=2, ensure_ascii=False))
