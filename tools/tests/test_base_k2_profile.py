"""Check the base K2 (F021) profile against its hardware limits."""

import re
import unittest

from test_macro_rendering import ROOT, model_config, printer, render

# Sections for hardware the base K2 does not have.
PRO_ONLY = {
    'chamber_heater_circulation_fan chamber_heater_fan',
    'heater_generic chamber_heater',
    'verify_heater chamber_heater',
    'ptc_power_limiter',
    'k2_print_warmup chamber_assist',
    'thermistor k2pro_bed',
}


class BaseK2ProfileTests(unittest.TestCase):
    def setUp(self):
        self.config = model_config('base')

    def pair(self, section, option):
        return [float(value) for value in self.config[section][option].split(',')]

    def test_matches_the_pro_except_for_missing_hardware(self):
        base, pro = set(self.config.sections()), set(model_config('pro').sections())
        self.assertEqual(pro - base, PRO_ONLY)
        self.assertEqual(base - pro, {'thermistor k2_bed'})

    def test_no_setting_refers_to_a_chamber_heater(self):
        text = (ROOT / 'models/k2.cfg').read_text(encoding='utf-8')
        settings = re.sub(r'#.*', '', text)
        self.assertNotIn('chamber_heater', settings)
        feedback = self.config['fan_feedback']
        self.assertFalse(feedback['shutdown_fans'])
        self.assertEqual(len(feedback['fan_objects'].split(',')),
                         len(feedback['fan_names'].split(',')))

    def test_bed_keeps_the_stock_220v_power_limit(self):
        bed = self.config['heater_bed']
        self.assertEqual(float(bed['max_power']), 0.5)
        self.assertEqual(float(bed['max_temp']), 115)

    def test_probe_and_service_positions_stay_in_reach(self):
        x_max = float(self.config['stepper_x']['position_max'])
        y_max = float(self.config['stepper_y']['position_max'])
        self.assertEqual((x_max, y_max), (262, 262))
        for section, option in (('bed_mesh', 'mesh_max'), ('prtouch', 'home_xy'),
                                ('bed_mesh', 'zero_reference_position')):
            with self.subTest(option=option):
                x, y = self.pair(section, option)
                self.assertLessEqual(x, 260)
                self.assertLessEqual(y, 260)
        zone, box = self.config['extended_zone_transform'], self.config['box']
        self.assertEqual(float(zone['standard_y_max']), y_max)
        # The stock Y rail ends at 296.5 mm.
        self.assertLess(float(zone['extended_y_max']), 296.5)
        for option in ('wastebin_pos_y', 'clean_brush_y', 'clean_pad_front_y'):
            self.assertLess(float(box[option]), float(zone['extended_y_max']))
        self.assertLessEqual(float(box['wastebin_approach_y']), y_max)
        positions = [float(box[option]) for option in (
            'wastebin_pos_x', 'clean_chute_left_x', 'clean_chute_right_x',
            'clean_pad_left_x', 'clean_pad_right_x')]
        self.assertGreaterEqual(min(positions), float(zone['safe_x_min']))
        self.assertLessEqual(max(positions), float(zone['safe_x_max']))
        for axis, value in re.findall(r'([XY])(\d+)', box['filament_retry_moves']):
            self.assertLessEqual(float(value), x_max if axis == 'X' else y_max)

    def test_cartographer_scan_stays_on_the_bed(self):
        scan = model_config('base', cartographer=True)
        offset = float(scan['cartographer']['y_offset'])
        radius = float(scan['cartographer scan']['mesh_max_corner_radius'])
        x_max, y_max = (float(value) for value in scan['bed_mesh']['mesh_max'].split(','))
        self.assertLessEqual(x_max + radius, 260)
        self.assertLessEqual(y_max - offset, 260)
        self.assertEqual(scan['bed_mesh']['zero_reference_position'],
                         self.config['bed_mesh']['zero_reference_position'])

    def test_bottom_switch_fits_the_z_travel(self):
        z_max = float(self.config['stepper_z']['position_max'])
        zmax = float(self.config['z_align']['zmax'])
        # Nominal height: every unit's switch must sit at or above zmax, so that
        # the first rise never stops closer to the nozzle than intended.
        self.assertEqual(zmax, 260)
        self.assertEqual(z_max, zmax + 2.5)

    def test_unverified_rear_pad_wipe_is_off(self):
        self.assertEqual(self.config['prtouch']['auto_scrub'], 'False')

    def test_chamber_targets_only_ventilate(self):
        device = printer('base')
        settings = device['configfile']['settings']
        for section in ('k2_print_warmup', 'temperature_fan chamber_fan'):
            for key, value in settings[section].items():
                try:
                    settings[section][key] = float(value)
                except (TypeError, ValueError):
                    pass
        for target, exhaust in ((0, 35), (35, 35), (50, 50), (60, 60)):
            with self.subTest(target=target):
                self.assertEqual(
                    render('macros.cfg', 'M141', device, {'S': target}),
                    ['SET_TEMPERATURE_FAN_TARGET TEMPERATURE_FAN=chamber_fan '
                     f'TARGET={float(exhaust)}'])
                self.assertFalse([line for line in render(
                    'macros.cfg', 'M191', device, {'S': target})
                    if line.startswith('WAIT_FOR_CHAMBER')])


if __name__ == '__main__':
    unittest.main()
