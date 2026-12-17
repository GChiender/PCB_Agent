"""Electrical limits are conditional engineering checks, not hardware measurements."""
from itertools import product
from pathlib import Path
from audit import load,save,require
import sys,math

def host(vbus,r_top,r_low,leak_A=0):
    return (vbus/r_top-leak_A)/(1/r_top+1/r_low)

def run(folder):
    power=load(folder/'plane-dc.json')
    sim=power['mesh']['0.2']
    def rail(v,net,trip,guard,tol):
        lo=v*(1-tol)-(sim[net]['worst_mV']+sim['GND']['worst_mV'])*1e-3
        high=v*(1+tol)
        th=trip*1.015*1.025 # upper accuracy and upper hysteresis stacked
        return dict(tolerance_pct=100*tol,low_with_drop_V=round(lo,6),high_V=round(high,6),
            falling_min_V=round(trip*.985,5),release_max_screen_V=round(th,6),
            threshold_margin_mV=round((lo-th)*1000,3),min_function_margin_mV=round((lo-guard)*1000,3))
    supply={'VDD12':rail(1.2,'VDD12',1.12,1.08,.01),
            'VDD33':rail(3.3,'VDD33',3.07,3.135,.01),
            'reject_3pct_1V2':rail(1.2,'VDD12',1.12,1.08,.03)}
    require(all(supply[n]['threshold_margin_mV']>0 for n in ('VDD12','VDD33')),'candidate supply cannot release')
    require(supply['reject_3pct_1V2']['threshold_margin_mV']<0,'supply counterexample')
    values=[host(v,12000*rt,22000*rb,il*1e-6) for v,rt,rb,il in product((4.5,5.5),(.99,1.01),(.99,1.01),(-5,5))]
    detect=dict(raw_hub_divider_high_V=round(host(5.5,50000,100000),4),
                direct_C_check_nominal_low_V=round(host(4.50,43000,49900),4),
                direct_C_check_nominal_high_V=round(host(5.50,43000,49900),4),
                after_divider_min_V=round(min(values),4),after_divider_max_V=round(max(values),4),
                schmitt_VT_plus_sampled_V={'at_3V':1.92,'at_4p5V':2.74},buffer_input_operating_max_V=5.5,
                powered_high_screen_V=round(min(values)-2.74,5),
                floating_host_input_leak_screen_V=round(5e-6*22000*1.01,5),
                off_output_from_Ioff_V=round(10e-6*10000*1.01,5),host_cap_uF=.1,
                caveat='VT+ is tabulated at discrete supplies. 2.74 V is a conservative screening reference, not a guaranteed continuous curve. Check host-first ramp and power-off leakage.')
    require(detect['powered_high_screen_V']>0 and max(values)<5.5,'host divider')
    require(detect['raw_hub_divider_high_V']>3.6,'raw divider negative control')
    sw=dict(ports=6,case_A=.9,all_ports_A=5.4,nominal_out_W=27,mosfet_max_mohm=135,
            single_loss_mW=109.35,six_loss_mW=656.1,short_limit_at_exact_20k_A=[1.20,1.295,1.375],
            six_coincident_upper_screen_A=8.25,oc_fault_filter_ms=[3,7.5,11],
            enable_VIH_V=1.1,enable_VIL_V=.66,hub_VOL_max_V=.4,
            fault_VOL_max_at_1mA_V=.18,estimated_high_V_at_50k_and_1p5uA_leak=round(3-50e3*1.5e-6,4),
            output_cap_nominal_uF=150,unselected_tolerance_uF=[120,180],lab_bin_uF=[120,150],
            example_inrush_150u_5p1V_at_1ms_A=.765,
            case_notes='Check actual current-limit resistor tolerance, rail impedance, contact balance, deglitch and hot plug. Coincident maximum is an overload scenario.')
    timing=dict(t10_90_us_max=400,v12_before_or_with_v33=True,minimum_asserted_width_us=5,reset_pullup_ohm=12000,reset_pullup_min_ohm=11880,
                strap_hold_min_ms=1,CT_open_delay_ms=[12,20,28],osc_max_start_ms=2,
                early_release_margin_screen_ms=9.6,osc_tolerance_ppm=25,first_year_aging_ppm=3,
                oscillation_screen_ppm=28,duty_target_pct=[40,60],jitter_target_RMS_ps_lt=100,
                warning='Assumes both ramps complete within 400 us of threshold crossing. Check reference stability before reset release and correct host detection across every rail transition.')
    chip=dict(TA_typ_C=25,case_6SS_mW=1333,case_6SS_HS_mW=1545,reported_max_W=2.15,
              A0_reset_noVBUS_suspend_mW=[82,80.8,82],DS00002236E_reset_noVBUS_suspend_mW=[16,23,23],
              theta_reference_only_C_per_W=19,temperature_rise_illustration_C=40.85,
              caveat='2S2P thermal reference only. Actual 2S4P hotspot, airflow, enclosure and TJ not verified.')
    result=dict(rails=supply,host=detect,ports=sw,timing=timing,chip=chip,
                disposition='ENGINEERING STUDY ONLY',engineering_release=False)
    save(folder/'electrical.json',result)
    print(supply);print(detect)
    return result
if __name__=='__main__':run(Path(sys.argv[1]))
