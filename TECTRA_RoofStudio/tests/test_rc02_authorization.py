"""ISS-017: exercise actual validator, not a mock decision resolver."""
import unittest
import test_checkpoint03 as prior
import verify_release as vr


def decision(id, kind, phase='00', version='0.1.2', **fields):
    value = dict(id=id, phase=phase, release_version=version,
                 decision=kind, authority='independent_management',
                 approved=(kind == 'approve'))
    value.update(fields)
    return value


class AuthorizationPrecedence(unittest.TestCase):
    def entry(self):
        s, m, a, d = prior.ApprovedReleasePolicy().fixture()
        s.update(current_phase='01', release_version='0.2.0', phase_status='release_candidate',
                 current_authorized_assignment_id='N', next_phase_authorized=False)
        m.update(phase='01', version='0.2.0', status='release_candidate', approved=False,
                 assignment_id='N', previous_baseline='0.1.2', previous_development_version='0.1.2',
                 next_phase_authorized=False)
        a.update(id='N', phase='01', authorization='continue', release_version='0.2.0',
                 next_phase_authorized=False, phase_entry_authorization_id='N')
        del a['next_authorization_id']
        return s, m, a, d

    def select_entry(self, s, m, a, identifier):
        s['current_authorized_assignment_id'] = m['assignment_id'] = a['id'] = a['phase_entry_authorization_id'] = identifier

    def test_active_entry(self):
        vr.validate_state(*self.entry())

    def test_stop_revokes_entry(self):
        s,m,a,d = self.entry(); d.append(decision('STOP','stop'))
        with self.assertRaises(ValueError): vr.validate_state(s,m,a,d)

    def test_reject_revokes_entry(self):
        s,m,a,d = self.entry(); d.append(decision('REJ','reject'))
        with self.assertRaises(ValueError): vr.validate_state(s,m,a,d)

    def test_new_authorization_supersedes_old_entry(self):
        s,m,a,d = self.entry(); d.append(decision('N2','authorize_next',target_phase='01'))
        with self.assertRaises(ValueError): vr.validate_state(s,m,a,d)
        self.select_entry(s,m,a,'N2'); vr.validate_state(s,m,a,d)

    def test_explicit_reinstatement_and_new_authorization(self):
        s,m,a,d = self.entry(); d.extend([decision('STOP','stop'),decision('A2','approve'),decision('N2','authorize_next',target_phase='01')])
        self.select_entry(s,m,a,'N2'); vr.validate_state(s,m,a,d)

    def test_reauthorization_without_reapproval_rejected(self):
        s,m,a,d = self.entry(); d.extend([decision('STOP','stop'),decision('N2','authorize_next',target_phase='01')]); self.select_entry(s,m,a,'N2')
        with self.assertRaises(ValueError): vr.validate_state(s,m,a,d)

    def test_reapproval_does_not_revive_old_authorization(self):
        s,m,a,d = self.entry(); d.extend([decision('STOP','stop'),decision('A2','approve')])
        with self.assertRaises(ValueError): vr.validate_state(s,m,a,d)

    def test_unrelated_decisions_do_not_revoke(self):
        s,m,a,d = self.entry(); d.extend([decision('OTHER_RELEASE','stop',version='0.1.1'),decision('OTHER_PHASE','reject',phase='02')]); vr.validate_state(s,m,a,d)

    def test_entry_authorization_requires_prior_approval(self):
        s,m,a,d = self.entry(); d.reverse()
        with self.assertRaises(ValueError): vr.validate_state(s,m,a,d)

    def test_entry_reference_matches_active_authorization(self):
        s,m,a,d = self.entry(); d.append(decision('N2','authorize_next',target_phase='01')); a['phase_entry_authorization_id']='N2'
        with self.assertRaises(ValueError): vr.validate_state(s,m,a,d)

    def test_current_approval_rejected_after_stop(self):
        s,m,a,d = prior.ApprovedReleasePolicy().fixture(); d.append(decision('STOP','stop'))
        with self.assertRaises(ValueError): vr.validate_state(s,m,a,d)

    def test_current_next_permission_must_be_latest(self):
        s,m,a,d = prior.ApprovedReleasePolicy().fixture(); d.append(decision('N2','authorize_next',target_phase='01'))
        with self.assertRaises(ValueError): vr.validate_state(s,m,a,d)
        a['next_authorization_id']='N2'; vr.validate_state(s,m,a,d)

    def test_continuation_does_not_restore_revoked_approval(self):
        s,m,a,d = self.entry(); d.extend([decision('STOP','stop'),decision('C','continue')])
        with self.assertRaises(ValueError): vr.validate_state(s,m,a,d)

    def test_superseded_current_continuation(self):
        s,m,a,d = prior.AuthorizationRegression().fixture(); d.append(decision('STOP','stop',version='0.1.1'))
        with self.assertRaises(ValueError): vr.validate_state(s,m,a,d)
        d.append(decision('R','revise',version='0.1.1')); s['current_authorized_assignment_id']=m['assignment_id']=a['id']='R'; vr.validate_state(s,m,a,d)

    def test_later_phase_revision_cannot_reuse_revoked_entry(self):
        s,m,a,d = self.entry(); d.extend([decision('STOP','stop'),decision('R','revise',phase='01',version='0.2.0')]); s.update(release_version='0.2.1',current_authorized_assignment_id='R'); m.update(version='0.2.1',assignment_id='R',previous_development_version='0.2.0'); a.update(id='R',release_version='0.2.1',authorized_from_release='0.2.0')
        with self.assertRaises(ValueError): vr.validate_state(s,m,a,d)

    def test_rejected_release_can_record_revoked_historical_approval(self):
        s,m,a,d = prior.ApprovedReleasePolicy().fixture(); d.append(decision('STOP','stop')); s.update(phase_status='rejected',current_authorized_assignment_id='STOP',last_approved_phase=None,last_approved_release=None,next_phase_authorized=False); m.update(status='rejected',approved=False,assignment_id='STOP',next_phase_authorized=False); a.update(id='STOP',authorization='stop',next_phase_authorized=False); del a['next_authorization_id']; vr.validate_state(s,m,a,d)

    def test_current_candidate_stop_cannot_be_bypassed_by_prior_revision(self):
        s,m,a,d = prior.AuthorizationRegression().fixture(); d.append(decision('STOP','stop'))
        with self.assertRaises(ValueError): vr.validate_state(s,m,a,d)

    def test_current_candidate_rejection_cannot_be_bypassed_by_entry(self):
        s,m,a,d = self.entry(); d.append(decision('REJ','reject',phase='01',version='0.2.0'))
        with self.assertRaises(ValueError): vr.validate_state(s,m,a,d)

    def test_phase_only_approval_blocks_entry(self):
        s,m,a,d = self.entry(); d[0]['conditions']={'phase_only':True}
        with self.assertRaises(ValueError): vr.validate_state(s,m,a,d)

    def test_next_grant_condition_applies_to_source_not_target_onward_flag(self):
        s,m,a,d = self.entry(); d[1]['conditions']={'next_phase_authorized':True}; a['conditions']=d[1]['conditions']; vr.validate_state(s,m,a,d)

    def test_prior_baseline_pointer_must_match_entry(self):
        s,m,a,d = self.entry(); d.append(decision('A_OTHER','approve',version='0.1.1')); s['last_approved_release']=m['previous_baseline']='0.1.1'
        with self.assertRaises(ValueError): vr.validate_state(s,m,a,d)
