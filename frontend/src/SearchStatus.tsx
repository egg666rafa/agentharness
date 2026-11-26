import {Search} from 'lucide-react';
import type {SearchState} from './types';
export function SearchStatus({search}:{search?:SearchState}){
 if(!search)return null;
 const text=search.configured?('搜索 · '+(search.provider==='exa'?'Exa':search.provider)):'搜索未配置';
 return <span className="search-status" title={search.reason||text}><Search size={13}/>{text}</span>;
}