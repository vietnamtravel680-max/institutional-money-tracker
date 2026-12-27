update public.amfi_monthly_category_aum
set group_name = case
  when group_name='Growth/Equity Oriented Schemes' then 'Equity Schemes'
  when group_name='Income/Debt Oriented Schemes' then 'Debt Schemes'
  when group_name='Solution Oriented Schemes **' then 'Solution Oriented Schemes'
  else group_name
end
where row_type='GROUP'
  and section_name='Open ended Schemes'
  and group_name in (
    'Growth/Equity Oriented Schemes',
    'Equity Schemes',
    'Income/Debt Oriented Schemes',
    'Debt Schemes',
    'Solution Oriented Schemes',
    'Solution Oriented Schemes **'
  );
