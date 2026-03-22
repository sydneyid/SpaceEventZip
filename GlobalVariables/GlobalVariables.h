#pragma once
#ifndef GLOBALVARIABLES_H
#define GLOBALVARIABLES_H

#include <string>


const int global_x_max = 1280;
const int global_x_min = 0;

const int global_y_max = 720;
const int global_y_min = 0;
const char global_value_separator = ',';
const std::string global_header_word = "%geometry:";
const std::string global_header_string = global_header_word+to_string(global_x_max)+(global_value_separator)+to_string(global_y_max);



#endif